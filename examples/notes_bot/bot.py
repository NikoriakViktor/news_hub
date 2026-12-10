"""Бот нотаток: aiogram 3 (polling) — клієнт API нотаток (api.py). Своєї бази в бота немає.

Будь-який текст — нова нотатка. «📝 Мої нотатки» — список з кнопками «✏️ N» і «🗑 N».
Змінити — бот чекає наступне повідомлення (єдиний стан FSM, у пам'яті процесу).
API недоступний чи відповів помилкою — коротка ввічлива фраза, а не traceback.
"""
import asyncio
import html
import logging
import os
from typing import Any

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.client.telegram import TelegramAPIServer
from aiogram.filters import Command, CommandStart, ExceptionTypeFilter, StateFilter
from aiogram.filters.callback_data import CallbackData
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (BotCommand, CallbackQuery, ErrorEvent, InlineKeyboardButton, InlineKeyboardMarkup,
                           KeyboardButton, Message, ReplyKeyboardMarkup)

logger = logging.getLogger("notes_bot")
NEW, MINE, HELP = "➕ Нова нотатка", "📝 Мої нотатки", "❓ Допомога"
SHOW = 10                                                   # скільки нотаток показувати в списку
HELP_TEXT = ("Напиши будь-який текст — я збережу його як нотатку.\n"
             f"{MINE} — список: ✏️ змінити, 🗑 видалити.")
MENU = ReplyKeyboardMarkup(keyboard=[[KeyboardButton(text=NEW), KeyboardButton(text=MINE)],
                                     [KeyboardButton(text=HELP)]], resize_keyboard=True)


class ApiError(Exception):
    """API відповів помилкою: args = (status, текст); status 0 — API недоступний."""


class NotesApi:
    """HTTP-клієнт API нотаток: ключ X-API-Key — у кожному запиті."""

    def __init__(self, base_url: str, api_key: str, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self.http = httpx.AsyncClient(base_url=base_url, headers={"X-API-Key": api_key}, transport=transport)

    async def call(self, method: str, path: str, **kwargs: Any) -> Any:
        try:
            response = await self.http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ApiError(0, repr(error)) from error
        if response.status_code >= 400:
            raise ApiError(response.status_code, response.text)
        return response.json() if response.content else None

    async def add(self, chat_id: int, text: str) -> None:
        await self.call("POST", "/api/notes", json={"chat_id": chat_id, "text": text})

    async def notes(self, chat_id: int, limit: int) -> list[dict[str, Any]]:
        return await self.call("GET", "/api/notes", params={"chat_id": chat_id, "limit": limit})  # type: ignore[no-any-return]

    async def edit(self, chat_id: int, note_id: int, text: str) -> None:
        await self.call("PATCH", f"/api/notes/{note_id}", params={"chat_id": chat_id}, json={"text": text})

    async def delete(self, chat_id: int, note_id: int) -> None:
        await self.call("DELETE", f"/api/notes/{note_id}", params={"chat_id": chat_id})


class NoteButton(CallbackData, prefix="note"):
    act: str                                                # edit / delete / cancel
    id: int = 0


class EditNote(StatesGroup):
    text = State()                                          # чекаємо новий текст нотатки


def button(text: str, data: NoteButton) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data.pack())


async def notes_screen(api: NotesApi, chat_id: int) -> tuple[str, InlineKeyboardMarkup | None]:
    """Список: найновіші SHOW нотаток; більше — пишемо, що показано не все."""
    notes = await api.notes(chat_id, SHOW + 1)
    if not notes:
        return "Нотаток поки немає — просто напиши текст.", None
    lines = [f"<b>{n}.</b> {html.escape(note['text'])}" for n, note in enumerate(notes[:SHOW], 1)]
    if len(notes) > SHOW:
        lines.append(f"<i>Показано {SHOW} найновіших.</i>")
    rows = [[button(f"✏️ {n}", NoteButton(act="edit", id=note["id"])),
             button(f"🗑 {n}", NoteButton(act="delete", id=note["id"]))] for n, note in enumerate(notes[:SHOW], 1)]
    return "📝 <b>Мої нотатки</b>\n\n" + "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


dp = Dispatcher()      # диспетчер — теж роутер: handlers реєструємо прямо на ньому; FSM — у пам'яті


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("Привіт! Я зберігаю нотатки.\n" + HELP_TEXT, reply_markup=MENU)


@dp.message(F.text == HELP)
@dp.message(Command("help"))
async def help_(message: Message) -> None:
    await message.answer(HELP_TEXT, reply_markup=MENU)


@dp.message(F.text == NEW)
async def new(message: Message, state: FSMContext) -> None:
    await state.clear()                                     # кнопка меню скасовує незавершене редагування
    await message.answer("Напиши текст нотатки наступним повідомленням.")


@dp.message(F.text == MINE)
@dp.message(Command("notes"))
async def mine(message: Message, api: NotesApi, state: FSMContext) -> None:
    await state.clear()
    text, markup = await notes_screen(api, message.chat.id)
    await message.answer(text, reply_markup=markup)


@dp.message(StateFilter(EditNote.text), F.text)
async def edit_text(message: Message, state: FSMContext, api: NotesApi) -> None:
    note_id = (await state.get_data())["note_id"]
    await state.clear()
    await api.edit(message.chat.id, note_id, message.text or "")
    await message.answer("✏️ Змінено.")
    await mine(message, api, state)


@dp.message(F.text)
async def save(message: Message, api: NotesApi) -> None:
    await api.add(message.chat.id, message.text or "")
    await message.answer("✅ Збережено. Усі нотатки — «📝 Мої нотатки».")


@dp.callback_query(NoteButton.filter())
async def on_button(callback: CallbackQuery, callback_data: NoteButton, state: FSMContext, api: NotesApi) -> None:
    chat_id = callback.message.chat.id if callback.message else callback.from_user.id
    if callback_data.act == "edit":
        await state.set_state(EditNote.text)
        await state.update_data(note_id=callback_data.id)
        cancel = InlineKeyboardMarkup(inline_keyboard=[[button("✖️ Скасувати", NoteButton(act="cancel"))]])
        await callback.answer()
        if isinstance(callback.message, Message):
            await callback.message.answer("Напиши новий текст нотатки.", reply_markup=cancel)
        return
    if callback_data.act == "cancel":
        await state.clear()
        await callback.answer("Скасовано")
        return
    await api.delete(chat_id, callback_data.id)
    await callback.answer("🗑 Видалено")
    text, markup = await notes_screen(api, chat_id)
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=markup)


ERRORS = {0: "😕 Сервер нотаток зараз недоступний — спробуй трохи пізніше.",
          404: "🤷 Такої нотатки вже немає.", 422: "😕 Не вийшло: текст має бути до 1000 символів."}


@dp.errors(ExceptionTypeFilter(ApiError))
async def on_api_error(event: ErrorEvent) -> None:
    """Помилка API → одна зрозуміла фраза людині (не traceback); подробиці — у лог."""
    logger.warning("API нотаток: %r", event.exception)
    text = ERRORS.get(event.exception.args[0], "😕 Щось пішло не так — спробуй ще раз.")
    if event.update.callback_query is not None:
        await event.update.callback_query.answer(text, show_alert=True)
    elif event.update.message is not None:
        await event.update.message.answer(text)


def create_bot(token: str, telegram_url: str | None = None) -> Bot:
    """telegram_url — інший сервер Bot API (у тестах — двійник Telegram)."""
    session = AiohttpSession(api=TelegramAPIServer.from_base(telegram_url)) if telegram_url else None
    return Bot(token, session=session, default=DefaultBotProperties(parse_mode="HTML"))


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    token, key = os.getenv("BOT_TOKEN", ""), os.getenv("NOTES_API_KEY", "")
    if not token or not key:
        raise SystemExit("Задай BOT_TOKEN і NOTES_API_KEY (див. .env.example)")
    dp["api"] = NotesApi(os.getenv("API_URL", "http://127.0.0.1:8010"), key)   # api — у кожен handler за назвою
    bot = create_bot(token)
    await bot.set_my_commands([BotCommand(command="start", description="Почати"),
                               BotCommand(command="notes", description="Мої нотатки"),
                               BotCommand(command="help", description="Що вміє бот")])
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())


if __name__ == "__main__":
    asyncio.run(main())
