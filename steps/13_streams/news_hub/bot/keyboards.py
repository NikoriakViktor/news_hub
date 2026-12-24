"""Кнопки бота (крок 9): головне меню (reply-клавіатура) і кнопки під повідомленнями (inline).

Два види клавіатур Telegram:
- **reply** (`ReplyKeyboardMarkup`) — замість звичайної клавіатури телефона; натискання = звичайне текстове
  повідомлення «📰 Новини». Нова reply-клавіатура **замінює** стару — так /start прибирає кнопки, що лишилися
  від попереднього бота на тому самому токені. `is_persistent=False` — людина може згорнути меню
  значком біля поля введення (з `True` Telegram не дає його сховати).
- **inline** (`InlineKeyboardMarkup`) — під конкретним повідомленням; натискання приходить як `callback_query`
  з рядком `callback_data` (до 64 байтів), і бот може **змінити те саме повідомлення** (`editMessageText`).

`callback_data` — не довільний рядок, а `CallbackData` aiogram: `NewsPage(offset=5, size=5).pack()` →
`"pg:5:5:"`; у handler приходить уже розібраний об'єкт з типами. У даних — лише id і числа: слово з 40
кириличних літер — це 80 байтів, більше за ліміт Telegram, тому кнопка «❌ слово» несе id підписки.
"""
from aiogram.filters.callback_data import CallbackData
from aiogram.types import (InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton, ReplyKeyboardMarkup,
                           WebAppInfo)
from aiogram.utils.keyboard import InlineKeyboardBuilder

BTN_NEWS, BTN_DIGEST, BTN_SEARCH, BTN_ASK = "📰 Новини", "🧭 Дайджест", "🔎 Пошук", "💬 Запитати"
BTN_WORLD = "🌍 Світ"                               # світові стрічки (sites.py)
BTN_SUBS, BTN_STATS, BTN_HELP, BTN_ADMIN, BTN_APP = "🔔 Підписки", "📊 Статистика", "❓ Допомога", "🛠 Адмін", \
    "📱 Застосунок"


class Nav(CallbackData, prefix="nav"):
    """Перехід на екран: menu, news, digest, search, ask, subs, stats, help, admin, sources, cancel, …"""
    to: str


class NewsPage(CallbackData, prefix="pg"):
    offset: int
    size: int
    topic: str = ""
    group: str = ""                                 # "" — уся стрічка; ua / world / crypto (sites.GROUPS)


class Card(CallbackData, prefix="card"):
    """Картка новини; act: show / analyze / explain. offset < 0 — картка не зі стрічки (пошук, питання)."""
    act: str
    id: int
    offset: int = -1
    size: int = 5
    topic: str = ""
    group: str = ""


class Unsub(CallbackData, prefix="un"):
    id: int


class TopicDel(CallbackData, prefix="td"):
    """«❌ тема» — за id: текст теми (до 200 літер) не влазить у 64 байти callback_data."""
    id: int


class Daily(CallbackData, prefix="daily"):
    on: bool
    hour: int = 9


class Scrape(CallbackData, prefix="scrape"):
    source: str                                     # live / snapshot


class Src(CallbackData, prefix="src"):
    act: str                                        # fetch / delete
    id: int


def main_menu(admin: bool = False, webapp_url: str | None = None) -> ReplyKeyboardMarkup:
    rows = [[KeyboardButton(text=BTN_NEWS), KeyboardButton(text=BTN_WORLD), KeyboardButton(text=BTN_DIGEST)],
            [KeyboardButton(text=BTN_SEARCH), KeyboardButton(text=BTN_ASK)],
            [KeyboardButton(text=BTN_SUBS), KeyboardButton(text=BTN_STATS)],
            [KeyboardButton(text=BTN_HELP)] + ([KeyboardButton(text=BTN_ADMIN)] if admin else [])]
    if webapp_url:                                  # Telegram відкриває Mini App лише за https://
        rows.append([KeyboardButton(text=BTN_APP, web_app=WebAppInfo(url=webapp_url))])
    return ReplyKeyboardMarkup(keyboard=rows, resize_keyboard=True, is_persistent=False,
                               input_field_placeholder="Вибери кнопку або напиши питання…")


def menu_inline(admin: bool = False) -> InlineKeyboardMarkup:
    """Те саме меню під повідомленням — для «⬅️ Меню» без нового повідомлення."""
    kb = InlineKeyboardBuilder()
    for text, to in ((BTN_NEWS, "news"), (BTN_WORLD, "world"), (BTN_DIGEST, "digest"), (BTN_SEARCH, "search"), (BTN_ASK, "ask"),
                     (BTN_SUBS, "subs"), (BTN_STATS, "stats"), (BTN_HELP, "help")):
        kb.button(text=text, callback_data=Nav(to=to))
    if admin:
        kb.button(text=BTN_ADMIN, callback_data=Nav(to="admin"))
    kb.adjust(2)
    return kb.as_markup()


def back_row(*extra: InlineKeyboardButton) -> list[InlineKeyboardButton]:
    return [*extra, InlineKeyboardButton(text="⬅️ Меню", callback_data=Nav(to="menu").pack())]


def markup(rows: list[list[InlineKeyboardButton]]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[row for row in rows if row])


def button(text: str, data: CallbackData) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data.pack())


def cancel_markup() -> InlineKeyboardMarkup:
    return markup([[button("✖️ Скасувати", Nav(to="cancel"))]])
