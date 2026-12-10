"""Що робить бот на кожне повідомлення й натискання кнопки (крок 9). Бот — фронтенд нашого API.

Основа — `app/handlers/commands.py` стартового шаблону бота: `Router`, handlers з залежностями з `InjectMiddleware`.
Рефакторинг:
- **бот — клієнт HTTP API**: кожен екран — запит до FastAPI через `UserApi` (client.py), а не SQL у боті;
  ті самі перевірки, кеш, ліміти й помилки, що й для будь-якого іншого клієнта;
- **без вгадування синтаксису**: команда, кнопка меню і просто слово — одна дія (`parsing.parse_input`);
  незнайомий текст — підказка й меню, а не «Не знаю такої команди»;
- **навігація на місці**: натиснута inline-кнопка змінює те саме повідомлення (`show` → `editMessageText`),
  а на кожне натискання бот відповідає `answerCallbackQuery` — інакше в Telegram крутиться «годинник»;
- **діалог у кілька кроків** («➕ Додати» → наступне повідомлення — слово) — стани FSM aiogram у Redis;
- помилки API (429, 503, 404…) — одна ввічлива відповідь в `on_api_error`, а не в кожному handler;
- усе, що прийшло ззовні (ім'я, заголовок, слово), — через `esc` / `link` (formatting.py);
- адмінські дії — лише для `BOT_ADMIN_IDS` (бот перевіряє, а API ще раз перевіряє токен з роллю `admin`).

Порядок у роутері важливий: aiogram перевіряє handlers згори донизу — спершу стани FSM, «будь-який текст» —
останнім. Роутер будує `build_router()`, а не змінна модуля: aiogram прив'язує Router лише до одного Dispatcher.
"""
import asyncio
import logging
from typing import Any
from urllib.parse import urlsplit

from aiogram import F, Router
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import ExceptionTypeFilter, Filter, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, ErrorEvent, InlineKeyboardMarkup, Message, ReplyKeyboardMarkup

from .client import ApiError, UserApi
from .formatting import MAX_MESSAGE, esc, normalize_keyword, split_message
from .keyboards import (Card, Daily, NewsPage, Nav, Scrape, Src, TopicDel, Unsub, back_row, button, cancel_markup,
                        main_menu, markup, menu_inline)
from ..sites import GROUPS
from .parsing import is_menu_input, news_count, parse_input
from .views import (HELP, LLM_DOWN, NEWS_DEFAULT, NEWS_MAX, Screen, admin_view, ask_view, card_view, day_view, event_text,
                    digest_view, greeting, hint, job_status, news_page, retry_view, search_view, sources_view, stats_view,
                    subscriptions_view, trends_view)

logger = logging.getLogger("news_hub")

DIGEST_ANALYZE = 3                 # нових аналізів LLM на один дайджест — не більше (квота моделі)
MAX_SUBSCRIPTIONS = 10             # так само обмежує й API (409)
JOB_POLL, JOB_WAIT = 1.0, 60.0     # секунд: як часто питати статус збору і скільки чекати загалом
STALE = "Ця кнопка застаріла — відкрий меню ще раз."


class AskForm(StatesGroup):
    question = State()


class SearchForm(StatesGroup):
    query = State()


class SubscribeForm(StatesGroup):
    keyword = State()


class TopicForm(StatesGroup):
    text = State()


class SourceForm(StatesGroup):
    url = State()


class Act(Filter):
    """Фільтр «людина хоче цю дію»: команда, кнопка меню чи слово (parse_input). Аргумент — у `args`."""

    def __init__(self, *actions: str) -> None:
        self.actions = actions

    async def __call__(self, message: Message) -> bool | dict[str, Any]:
        if message.text is None:
            return False
        action, args = parse_input(message.text)
        return {"args": args} if action in self.actions else False


# ---------------------------------------------------------------------------
# Показ екрана: нове повідомлення або зміна того самого
# ---------------------------------------------------------------------------

async def answer_lines(message: Message, lines: list[str],
                       reply_markup: InlineKeyboardMarkup | ReplyKeyboardMarkup | None = None) -> None:
    """Довгий текст — кількома повідомленнями (розріз між рядками); кнопки — під останнім."""
    parts = split_message(lines)
    for number, part in enumerate(parts, 1):
        await message.answer(part, disable_web_page_preview=True,
                             reply_markup=reply_markup if number == len(parts) else None)


async def show(event: Message | CallbackQuery, screen: Screen, toast: str | None = None) -> None:
    """Повідомлення → нове повідомлення; кнопка → змінити те саме повідомлення і відповісти на натискання."""
    if isinstance(event, Message):
        await answer_lines(event, screen.text.split("\n"), screen.markup)
        return
    message = event.message
    if isinstance(message, Message) and len(screen.text) <= MAX_MESSAGE:
        try:
            await message.edit_text(screen.text, reply_markup=screen.markup, disable_web_page_preview=True)
        except TelegramBadRequest as error:
            if "message is not modified" not in error.message:
                raise
            toast = toast or "Нового поки немає"           # той самий текст і кнопки — Telegram відмовляє (400)
    elif isinstance(message, Message):                      # задовге для зміни — новими повідомленнями
        await answer_lines(message, screen.text.split("\n"), screen.markup)
    await event.answer(toast)


def user_name(message: Message) -> str:
    return message.from_user.first_name if message.from_user else "друже"


def chat_of(callback: CallbackQuery) -> int:
    return callback.message.chat.id if callback.message is not None else callback.from_user.id


# ---------------------------------------------------------------------------
# Екрани: дані з API → Screen
# ---------------------------------------------------------------------------

async def news_screen(api: UserApi, offset: int, size: int, topic: str = "", group: str = "") -> Screen:
    items = await api.news(offset, size + 1, topic, group)    # +1: чи є ще старіші
    topics = list((await api.stats()).ai_category)
    return news_page(items, offset, size, topic, topics, group=group)


async def card_screen(api: UserApi, data: Card, extra: str = "") -> Screen:
    """Картка + готовий аналіз події з кешу (GET, без моделі): суть і «чому важливо» видно одразу."""
    card = await api.news_item(data.id)
    insight = None if extra else await api.event_analysis(card.event_id or card.id)
    return card_view(card, data.offset, data.size, data.topic, extra, group=data.group, insight=insight)


async def digest_screen(api: UserApi, chat_id: int, analyze: bool) -> Screen:
    digest, note = await api.digest(), ""
    if analyze and digest.analysis and digest.pending:
        for news_id in digest.pending[:DIGEST_ANALYZE]:
            try:
                await api.analyze(news_id)
            except ApiError as error:                         # 429 чи модель недоступна — покажемо, що є
                logger.info("дайджест: аналіз %s не вдався: %s %s", news_id, error.status, error.detail)
                note = LLM_DOWN if llm_down(error) else api_error_text(error)
                break
        digest = await api.digest()
    try:
        settings = await api.chat_settings(chat_id)
    except ApiError:
        settings = None                                       # без JWT_SECRET немає й ранкового дайджесту
    return digest_view(digest, settings, note)


async def subs_screen(api: UserApi, chat_id: int, header: str = "") -> Screen:
    return subscriptions_view(await api.subscriptions(chat_id), header, await api.topics(chat_id))


def menu_screen(admin: bool) -> Screen:
    return Screen("🏠 <b>Головне меню</b>\nЩо подивимось?", menu_inline(admin))


def prompt_screen(text: str) -> Screen:
    return Screen(text, cancel_markup())


ASK_PROMPT = "💬 Напиши питання про новини — відповім за тим, що зібрав.\nНаприклад: <i>Що з курсом гривні?</i>"
SEARCH_PROMPT = "🔎 Напиши слово для пошуку в заголовках. Наприклад: <i>бюджет</i>"
SUBSCRIBE_PROMPT = ("🔔 Напиши одне слово — і я повідомлю, щойно з'явиться новина з ним.\n"
                    "Наприклад: <i>бюджет</i>. Передумав — «✖️ Скасувати».")
TOPIC_PROMPT = ("🎯 Опиши тему своїми словами — наприклад, <i>ціни на пальне й тарифи на світло</i>.\n"
                "Після кожного збору надішлю одне повідомлення, лише якщо буде щось саме про це. "
                "Передумав — «✖️ Скасувати».")
SOURCE_PROMPT = "📡 Надішли адресу RSS-стрічки, наприклад <i>https://www.pravda.com.ua/rss/view_news/</i>"
ADMIN_ONLY = "🔒 Цей розділ — лише для адміністратора."


# ---------------------------------------------------------------------------
# Повідомлення
# ---------------------------------------------------------------------------

async def cmd_start(message: Message, state: FSMContext, is_admin: bool, webapp_url: str | None) -> None:
    """Привітання і головне меню. Нова reply-клавіатура замінює будь-яку стару (і від попереднього бота)."""
    await state.clear()
    await message.answer(greeting(user_name(message)), reply_markup=main_menu(is_admin, webapp_url))


async def cmd_menu(message: Message, state: FSMContext, is_admin: bool, webapp_url: str | None) -> None:
    await state.clear()
    await message.answer("🏠 Головне меню — кнопки внизу екрана.", reply_markup=main_menu(is_admin, webapp_url))
    await show(message, menu_screen(is_admin))


async def cmd_help(message: Message, is_admin: bool, webapp_url: str | None) -> None:
    await message.answer(HELP, reply_markup=main_menu(is_admin, webapp_url))


async def cmd_news(message: Message, args: str, api: UserApi) -> None:
    count = news_count(args, NEWS_DEFAULT, NEWS_MAX)
    if count is None:
        await message.answer(f"Напиши, скільки новин показати: /news 5 (від 1 до {NEWS_MAX}).")
        return
    await show(message, await news_screen(api, 0, count))


async def cmd_world(message: Message, api: UserApi) -> None:
    await show(message, await news_screen(api, 0, NEWS_DEFAULT, group="world"))


async def cmd_digest(message: Message, api: UserApi) -> None:
    await show(message, await digest_screen(api, message.chat.id, analyze=True))


async def cmd_search(message: Message, args: str, api: UserApi, state: FSMContext) -> None:
    if not args:
        await state.set_state(SearchForm.query)
        await show(message, prompt_screen(SEARCH_PROMPT))
        return
    await run_search(message, api, args)


async def run_search(message: Message, api: UserApi, query: str) -> None:
    if not 2 <= len(query) <= 60:
        await message.answer("Для пошуку потрібно від 2 до 60 символів. Спробуй ще раз.")
        return
    await show(message, search_view(query, await api.search(query)))


async def cmd_ask(message: Message, args: str, api: UserApi, state: FSMContext) -> None:
    if not args:
        await state.set_state(AskForm.question)
        await show(message, prompt_screen(ASK_PROMPT))
        return
    await run_ask(message, api, args, state)


async def run_ask(message: Message, api: UserApi, question: str, state: FSMContext) -> None:
    if not 3 <= len(question) <= 300:
        await message.answer("Питання має бути від 3 до 300 символів.")
        return
    await show(message, await ask_screen(api, question, state))


async def ask_screen(api: UserApi, question: str, state: FSMContext) -> Screen:
    """Відповідь на питання; модель не відповіла — фраза й «Спробувати ще» (питання чекає в даних FSM:
    у callback_data 64 байти, а питання — до 300 символів)."""
    try:
        return ask_view(question, await api.ask(question))
    except ApiError as error:
        if not llm_down(error):
            raise
        logger.info("питання: модель не відповіла: %s %s", error.status, error.detail)
        await state.update_data(ask_retry=question)
        return retry_view(LLM_DOWN, Nav(to="ask_retry"))


async def cmd_subs(message: Message, api: UserApi) -> None:
    await show(message, await subs_screen(api, message.chat.id))


async def cmd_subscribe(message: Message, args: str, api: UserApi) -> None:
    keyword = normalize_keyword(args)
    if keyword is None:
        await message.answer("Використання: /subscribe &lt;слово&gt; — одне слово, 2–40 літер")
        return
    await message.answer(await subscribe(api, message.chat.id, keyword))


async def subscribe(api: UserApi, chat_id: int, keyword: str) -> str:
    try:
        result = await api.subscribe(chat_id, keyword)
    except ApiError as error:
        if error.status == 409:
            return f"Не більше {MAX_SUBSCRIPTIONS} підписок. Скасуй якусь: /unsubscribe &lt;слово&gt;"
        raise
    return f"✅ Підписка на «{esc(keyword)}»" if result.created else f"Підписка на «{esc(keyword)}» уже є"


async def cmd_unsubscribe(message: Message, args: str, api: UserApi) -> None:
    keyword = normalize_keyword(args)
    found = [s for s in await api.subscriptions(message.chat.id) if s.keyword == keyword]
    if not found:
        await message.answer("Такої підписки немає")
        return
    await api.unsubscribe(message.chat.id, found[0].id)
    await message.answer(f"Підписку на «{esc(found[0].keyword)}» скасовано")


async def cmd_stats(message: Message, api: UserApi) -> None:
    await show(message, stats_view(await api.stats()))


async def cmd_admin(message: Message, api: UserApi, is_admin: bool) -> None:
    if not is_admin:
        await message.answer(ADMIN_ONLY)
        return
    await show(message, admin_view(await api.features()))


async def cmd_scrape(message: Message, args: str, api: UserApi, is_admin: bool) -> None:
    """Адмін-команда: зібрати новини (`/scrape snapshot` — зі знімка) через `POST /api/scrape`.

    Сповіщення підписникам надсилає API після збору — так само, як для будь-якого іншого клієнта.
    """
    if not is_admin:
        logger.warning("/scrape від не-адміна %s", message.from_user.id if message.from_user else None)
        await message.answer("Ця команда — лише для адміністратора.")
        return
    report = await api.scrape("snapshot" if args.strip() == "snapshot" else "live")
    await message.answer(f"Зібрано: {report.news_found}, нових: {report.news_saved}, "
                         f"відхилено: {report.news_found - report.news_valid}")


async def cmd_cancel(message: Message, state: FSMContext, is_admin: bool, webapp_url: str | None) -> None:
    await state.clear()
    await message.answer("Гаразд, скасовано. Що далі?", reply_markup=main_menu(is_admin, webapp_url))


async def cmd_app(message: Message, webapp_url: str | None) -> None:
    if webapp_url:
        await message.answer("📱 Застосунок відкривається кнопкою «📱 Застосунок» унизу екрана.")
    else:
        await message.answer("📱 Застосунок поки не підключено: адміністратор задає WEBAPP_URL (адреса https://).")


async def ask_text(message: Message, api: UserApi, state: FSMContext) -> None:
    """Текст зі знаком питання — це питання до новин."""
    await run_ask(message, api, (message.text or "").strip(), state)


async def unknown(message: Message, is_admin: bool, webapp_url: str | None) -> None:
    """Будь-який інший текст: підказка й меню (клавіатура повертається, навіть якщо людина її сховала)."""
    await message.answer(hint(message.text or ""), reply_markup=main_menu(is_admin, webapp_url))


async def not_text(message: Message, is_admin: bool, webapp_url: str | None) -> None:
    await message.answer("Я розумію текст і кнопки 🙂 Вибери, що показати:",
                         reply_markup=main_menu(is_admin, webapp_url))


# --- відповіді в станах FSM ---------------------------------------------------

async def leave_state_on_menu(message: Message, state: FSMContext) -> None:
    """Кнопка меню чи команда замість відповіді — виходимо зі стану й віддаємо повідомлення звичайним handlers."""
    if is_menu_input(message.text or ""):
        await state.clear()
        raise SkipHandler()


async def search_input(message: Message, state: FSMContext, api: UserApi) -> None:
    await leave_state_on_menu(message, state)
    await state.clear()
    await run_search(message, api, (message.text or "").strip())


async def ask_input(message: Message, state: FSMContext, api: UserApi) -> None:
    await leave_state_on_menu(message, state)
    await state.clear()
    await run_ask(message, api, (message.text or "").strip(), state)


async def subscribe_input(message: Message, state: FSMContext, api: UserApi) -> None:
    await leave_state_on_menu(message, state)
    keyword = normalize_keyword(message.text or "")
    if keyword is None:                                     # стан лишається: чекаємо слово ще раз
        await message.answer("Це не схоже на одне слово 🙂 Напиши 2–40 літер без пробілів, наприклад «бюджет».",
                             reply_markup=cancel_markup())
        return
    await state.clear()
    header = await subscribe(api, message.chat.id, keyword)
    await show(message, await subs_screen(api, message.chat.id, header))


async def topic_input(message: Message, state: FSMContext, api: UserApi) -> None:
    await leave_state_on_menu(message, state)
    text = " ".join((message.text or "").split())
    if not 3 <= len(text) <= 200:                            # стан лишається: чекаємо тему ще раз
        await message.answer("Напиши тему словами — від 3 до 200 символів, наприклад «ціни на пальне й тарифи».",
                             reply_markup=cancel_markup())
        return
    await state.clear()
    try:
        topic = await api.add_topic(message.chat.id, text)
    except ApiError as error:
        if error.status not in (409, 422):
            raise
        header = f"❌ {esc(error.detail)}"
    else:
        if not topic.created:
            header = f"Тема «{esc(topic.text)}» уже є"
        else:
            how = ("модель підібрала слова для пошуку" if topic.smart
                   else "шукатиму за словами теми (модель вимкнена)")
            header = (f"✅ Тема «{esc(topic.text)}»: {how} — {esc(', '.join(topic.keywords))}.\n"
                      "Після кожного збору надішлю одне повідомлення, лише якщо буде щось про неї.")
    await show(message, await subs_screen(api, message.chat.id, header))


async def source_input(message: Message, state: FSMContext, api: UserApi, is_admin: bool) -> None:
    await leave_state_on_menu(message, state)
    await state.clear()
    if not is_admin:
        await message.answer(ADMIN_ONLY)
        return
    url = (message.text or "").strip()
    name = (urlsplit(url).hostname or "RSS").removeprefix("www.")
    try:
        source = await api.add_source(url, name)
        status = f"✅ Додано: {esc(source.name)}"
    except ApiError as error:
        if error.status not in (400, 409, 422):
            raise
        status = f"❌ Не додано: {esc(error.detail)}"
    await show(message, sources_view(await api.sources(), status))


# ---------------------------------------------------------------------------
# Кнопки під повідомленнями (callback_query)
# ---------------------------------------------------------------------------

async def on_nav(callback: CallbackQuery, callback_data: Nav, api: UserApi, state: FSMContext,
                 is_admin: bool) -> None:
    to, chat_id = callback_data.to, chat_of(callback)
    if to in ("admin", "sources", "source_add") and not is_admin:
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return
    if to == "cancel":
        await state.clear()
        await show(callback, menu_screen(is_admin), "Скасовано")
    elif to == "menu":
        await show(callback, menu_screen(is_admin))
    elif to == "news":
        await show(callback, await news_screen(api, 0, NEWS_DEFAULT))
    elif to == "world":
        await show(callback, await news_screen(api, 0, NEWS_DEFAULT, group="world"))
    elif to == "digest":
        await show(callback, await digest_screen(api, chat_id, analyze=True))
    elif to == "search":
        await state.set_state(SearchForm.query)
        await show(callback, prompt_screen(SEARCH_PROMPT))
    elif to == "ask":
        await state.set_state(AskForm.question)
        await show(callback, prompt_screen(ASK_PROMPT))
    elif to == "ask_retry":
        question = (await state.get_data()).get("ask_retry")
        if isinstance(question, str):
            await show(callback, await ask_screen(api, question, state))
        else:                                                # дані FSM застаріли — просимо питання знову
            await state.set_state(AskForm.question)
            await show(callback, prompt_screen(ASK_PROMPT))
    elif to == "subs":
        await show(callback, await subs_screen(api, chat_id))
    elif to == "sub_add":
        await state.set_state(SubscribeForm.keyword)
        await show(callback, prompt_screen(SUBSCRIBE_PROMPT))
    elif to == "topic_add":
        await state.set_state(TopicForm.text)
        await show(callback, prompt_screen(TOPIC_PROMPT))
    elif to == "stats":
        await show(callback, stats_view(await api.stats()))
    elif to == "trends":
        await show(callback, trends_view(await api.analytics("today")))
    elif to == "day":
        try:
            await show(callback, day_view(await api.day_summary("today")))
        except ApiError as error:
            if not llm_down(error):
                raise
            await show(callback, retry_view(LLM_DOWN, Nav(to="day"), button("⬅️ Дайджест", Nav(to="digest"))),
                       "Модель не відповіла")
    elif to == "help":
        await show(callback, Screen(HELP, markup([back_row()])))
    elif to == "admin":
        await show(callback, admin_view(await api.features()))
    elif to == "sources":
        await show(callback, sources_view(await api.sources()))
    elif to == "source_add":
        await state.set_state(SourceForm.url)
        await show(callback, prompt_screen(SOURCE_PROMPT))
    else:
        await callback.answer(STALE)


async def on_page(callback: CallbackQuery, callback_data: NewsPage, api: UserApi) -> None:
    size = max(1, min(callback_data.size, NEWS_MAX))
    group = callback_data.group if callback_data.group in GROUPS else ""
    await show(callback, await news_screen(api, max(callback_data.offset, 0), size, callback_data.topic, group))


async def on_card(callback: CallbackQuery, callback_data: Card, api: UserApi) -> None:
    if callback_data.act == "show":
        await show(callback, await card_screen(api, callback_data))
        return
    if callback_data.act not in ("analyze", "explain", "event"):
        await callback.answer(STALE)
        return
    features = await api.features()
    if not features.analysis:                               # чесно: моделі немає — не показуємо «аналіз»
        await show(callback, await card_screen(api, callback_data, f"ℹ️ <i>{esc(features.note or '')}</i>"),
                   "Аналіз вимкнено")
        return
    try:
        if callback_data.act == "analyze":
            await api.analyze(callback_data.id)
            await show(callback, await card_screen(api, callback_data), "Готово")
            return
        if callback_data.act == "event":
            card = await api.news_item(callback_data.id)
            result = await api.event_analysis(card.event_id or card.id, compute=True)
            await show(callback, await card_screen(api, callback_data, event_text(result)))
            return
        explained = await api.explain(callback_data.id)
    except ApiError as error:
        if not llm_down(error):
            raise
        logger.info("картка %s: модель не відповіла: %s %s", callback_data.id, error.status, error.detail)
        back = button("⬅️ До новини", callback_data.model_copy(update={"act": "show"}))
        await show(callback, retry_view(LLM_DOWN, callback_data, back), "Модель не відповіла")
        return
    extra = (f"🧒 <b>Простіше:</b> {esc(explained.text)}" if explained.text
             else f"ℹ️ <i>{esc(explained.note or '')}</i>")
    await show(callback, await card_screen(api, callback_data, extra))


async def on_unsubscribe(callback: CallbackQuery, callback_data: Unsub, api: UserApi) -> None:
    chat_id = chat_of(callback)
    found = [s for s in await api.subscriptions(chat_id) if s.id == callback_data.id]
    if not found:
        await show(callback, await subs_screen(api, chat_id), "Цієї підписки вже немає")
        return
    await api.unsubscribe(chat_id, callback_data.id)
    await show(callback, await subs_screen(api, chat_id), f"Підписку на «{found[0].keyword}» скасовано")


async def on_topic_delete(callback: CallbackQuery, callback_data: TopicDel, api: UserApi) -> None:
    chat_id = chat_of(callback)
    found = [t for t in await api.topics(chat_id) if t.id == callback_data.id]
    if not found:
        await show(callback, await subs_screen(api, chat_id), "Цієї теми вже немає")
        return
    await api.delete_topic(chat_id, callback_data.id)
    await show(callback, await subs_screen(api, chat_id), "Тему скасовано")


async def on_daily(callback: CallbackQuery, callback_data: Daily, api: UserApi) -> None:
    chat_id = chat_of(callback)
    await api.save_chat_settings(chat_id, callback_data.on, callback_data.hour)
    toast = (f"⏰ Щоранку о {callback_data.hour}:00 надішлю дайджест" if callback_data.on
             else "Ранковий дайджест вимкнено")
    await show(callback, await digest_screen(api, chat_id, analyze=False), toast)


async def on_scrape(callback: CallbackQuery, callback_data: Scrape, api: UserApi, is_admin: bool) -> None:
    """«🔄 Зібрати зараз»: 202 з job_id → питаємо статус і змінюємо те саме повідомлення, доки не готово."""
    if not is_admin:
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return
    job = await api.start_scrape("snapshot" if callback_data.source == "snapshot" else "live")
    text = job_status(job)
    await show(callback, admin_view(status=text), "Збір запущено")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + JOB_WAIT
    while job.status in ("queued", "running"):
        if loop.time() >= deadline:
            await edit_admin(callback, f"⌛ Збір ще триває (статус: {job.status}). Зазирни пізніше.")
            return
        await asyncio.sleep(JOB_POLL)
        job = await api.job(job.job_id)
        if job_status(job) != text:                         # той самий текст — Telegram відповів би 400
            text = job_status(job)
            await edit_admin(callback, text)


async def edit_admin(callback: CallbackQuery, status: str) -> None:
    if isinstance(callback.message, Message):
        screen = admin_view(status=status)
        await callback.message.edit_text(screen.text, reply_markup=screen.markup)


async def on_source(callback: CallbackQuery, callback_data: Src, api: UserApi, is_admin: bool) -> None:
    if not is_admin:
        await callback.answer(ADMIN_ONLY, show_alert=True)
        return
    if callback_data.act == "fetch":
        result = await api.fetch_source(callback_data.id)
        status = f"📥 Зібрано: {result.news_found}, нових: {result.news_saved}"
    else:
        await api.delete_source(callback_data.id)
        status = "🗑 Джерело видалено"
    await show(callback, sources_view(await api.sources(), status), status)


async def stale_button(callback: CallbackQuery) -> None:
    """Кнопка, якої бот уже не знає (стара версія, інший бот на тому самому токені): відповісти все одно треба."""
    await callback.answer(STALE)


# ---------------------------------------------------------------------------
# Помилки
# ---------------------------------------------------------------------------

def llm_down(error: ApiError) -> bool:
    """502 — провайдер LLM не відповів; 503 — breaker відпочиває після серії збоїв. Для людини це одне й те саме."""
    return error.status in (502, 503)


def api_error_text(error: ApiError) -> str:
    """Помилка API → зрозуміла людині фраза (простий текст: і для повідомлення, і для спливного вікна).

    Текст 502/503 від API людям не показуємо: там внутрішні причини (провайдер, коди) — вони для логу."""
    if error.status == 429:
        return f"⏳ Забагато запитів — спробуй через {error.retry_after or 60} с."
    if error.status == 0:
        return "😕 Сервер новин зараз недоступний. Спробуй трохи пізніше."
    if error.status in (401, 403):
        return f"🔒 {error.detail}"
    if error.status == 404:
        return f"🤷 Не знайшов: {error.detail}"
    if error.status == 503:
        return "⏸ Тимчасово недоступно — спробуй за хвилину."
    if error.status == 502:
        return "😕 Сервіс зараз не відповідає — спробуй за хвилину."
    return f"😕 Не вийшло: {error.detail}"


async def notify_error(event: ErrorEvent, text: str) -> None:
    update = event.update
    try:
        if update.callback_query is not None:
            await update.callback_query.answer(text[:200], show_alert=True)
        elif update.message is not None:
            await update.message.answer(esc(text))
    except TelegramBadRequest:
        logger.warning("не вдалося повідомити про помилку: %s", text)


async def on_api_error(event: ErrorEvent) -> None:
    error = event.exception
    assert isinstance(error, ApiError)
    logger.info("API відповів %s: %s", error.status, error.detail)
    await notify_error(event, api_error_text(error))


async def on_unexpected_error(event: ErrorEvent) -> None:
    logger.error("помилка в handler бота: %r", event.exception, exc_info=event.exception)
    await notify_error(event, "😕 Щось пішло не так. Спробуй ще раз трохи пізніше.")


def build_router() -> Router:
    """Новий Router з усіма handlers. Порядок реєстрації = порядок перевірки."""
    router = Router(name="news_hub")
    # 1. стани FSM: бот чекає відповідь на своє питання
    router.message(StateFilter(SearchForm.query), F.text)(search_input)
    router.message(StateFilter(AskForm.question), F.text)(ask_input)
    router.message(StateFilter(SubscribeForm.keyword), F.text)(subscribe_input)
    router.message(StateFilter(TopicForm.text), F.text)(topic_input)
    router.message(StateFilter(SourceForm.url), F.text)(source_input)
    # 2. дії: команда, кнопка меню чи слово — одне й те саме
    router.message(Act("start"))(cmd_start)
    router.message(Act("menu"))(cmd_menu)
    router.message(Act("help"))(cmd_help)
    router.message(Act("news"))(cmd_news)
    router.message(Act("world"))(cmd_world)
    router.message(Act("digest"))(cmd_digest)
    router.message(Act("search"))(cmd_search)
    router.message(Act("ask"))(cmd_ask)
    router.message(Act("subs"))(cmd_subs)
    router.message(Act("subscribe"))(cmd_subscribe)
    router.message(Act("unsubscribe"))(cmd_unsubscribe)
    router.message(Act("stats"))(cmd_stats)
    router.message(Act("admin"))(cmd_admin)
    router.message(Act("scrape"))(cmd_scrape)
    router.message(Act("cancel"))(cmd_cancel)
    router.message(Act("app"))(cmd_app)
    router.message(F.text.endswith("?"))(ask_text)
    # 3. решта — підказка й меню
    router.message(F.text)(unknown)
    router.message()(not_text)
    # кнопки під повідомленнями
    router.callback_query(Nav.filter())(on_nav)
    router.callback_query(NewsPage.filter())(on_page)
    router.callback_query(Card.filter())(on_card)
    router.callback_query(Unsub.filter())(on_unsubscribe)
    router.callback_query(TopicDel.filter())(on_topic_delete)
    router.callback_query(Daily.filter())(on_daily)
    router.callback_query(Scrape.filter())(on_scrape)
    router.callback_query(Src.filter())(on_source)
    router.callback_query()(stale_button)
    # помилки будь-якого handler вище
    router.errors(ExceptionTypeFilter(ApiError))(on_api_error)
    router.errors()(on_unexpected_error)
    return router
