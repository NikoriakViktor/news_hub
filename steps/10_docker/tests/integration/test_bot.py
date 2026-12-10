"""Крок 9: бот-фронтенд — aiogram по-справжньому, «Telegram» — двійник (tests/telegram_twin.py), дані — наш API
у тому самому процесі (httpx.ASGITransport) над тестовою базою.

Кожен тест надсилає update через `dp.feed_update` (як це робить webhook чи polling) — повідомлення (`say`) або
натискання кнопки (`press`) — і дивиться, що бот надіслав у «Telegram» або як змінив повідомлення. Двійник
перевіряє HTML за правилами Bot API: невалідна розмітка = бот мовчить.
"""
import json
from datetime import datetime

import pytest

from news_hub.api import app
from news_hub.bot.factory import allowed_updates, setup_bot_profile
from news_hub.bot.formatting import KYIV
from news_hub.llm import FakeLLM, LLMUnavailable
from news_hub.middleware import LIMITS
from news_hub.models import NewsItem, validate_news
from news_hub.notify import MorningDigest
from news_hub.repository import ChatSettingsRepository, NewsRepository, SubscriptionRepository
from news_hub.snapshot import load_snapshot

from .conftest import BotHarness

pytestmark = pytest.mark.asyncio


async def add_news(telegram: BotHarness, *titles: str, section: str = "rus") -> None:
    """Новини з адресами, як на rbc.ua: українські тексти — за /rus/, російські — за /ukr/ (models.LANGS)."""
    async with telegram.factory() as session:
        repo = NewsRepository(session)
        start = await repo.count()
        for number, title in enumerate(titles, start + 1):
            await repo.create(NewsItem.model_validate(
                {"title": title, "url": f"https://www.rbc.ua/{section}/news/test-{number}.html"}))
        await session.commit()


def analysis(category: str = "Економіка", sentiment: str = "позитивна", summary: str = "Ставку НБУ знижено") -> str:
    return json.dumps({"summary": summary, "category": category, "sentiment": sentiment,
                       "keywords": ["НБУ", "ставка"]}, ensure_ascii=False)


def real_llm(*replies: str | Exception) -> FakeLLM:
    """FakeLLM зі сценарієм, який API вважає справжньою моделлю (name ≠ "fake")."""
    llm = FakeLLM(replies)
    llm.name = "scripted"
    app.state.llm = llm
    return llm


def last_markup(telegram: BotHarness, chat_id: int = 1001) -> dict[str, object]:
    markup = telegram.twin.chat_messages(chat_id)[-1]["reply_markup"]
    assert isinstance(markup, dict)
    return markup


def keyboard_rows(markup: dict[str, object]) -> list[list[str]]:
    return [[button["text"] for button in row] for row in markup["keyboard"]]  # type: ignore[attr-defined]


# --- меню ------------------------------------------------------------------------

async def test_start_shows_menu_and_escapes_user_name(telegram: BotHarness) -> None:
    """Ім'я в Telegram може містити будь-що — у HTML воно йде екранованим; меню — reply-клавіатура."""
    [reply] = await telegram.say("/start", first_name="<Олена & Ко>")
    assert "<b>&lt;Олена &amp; Ко&gt;</b>" in reply
    assert "/subscribe &lt;слово&gt;" in reply
    markup = last_markup(telegram)
    assert keyboard_rows(markup) == [["📰 Новини", "🌍 Світ", "🧭 Дайджест"], ["🔎 Пошук", "💬 Запитати"],
                                     ["🔔 Підписки", "📊 Статистика"], ["❓ Допомога", "🛠 Адмін"]]   # 1001 — адмін
    assert markup["resize_keyboard"] is True and markup["is_persistent"] is False
    await telegram.say("/start", chat_id=2002)
    assert keyboard_rows(last_markup(telegram, 2002))[-1] == ["❓ Допомога"]


async def test_unknown_text_gets_hint_and_menu(telegram: BotHarness) -> None:
    for text in ("привіт", "/foo"):
        [reply] = await telegram.say(text)
        assert reply.startswith(f"🤔 Не зрозумів «{text}»") and "новини 5" in reply
        assert "keyboard" in last_markup(telegram)                                       # меню повертається


# --- новини ------------------------------------------------------------------------

async def test_news_cards_newest_first_ukrainian_only(telegram: BotHarness) -> None:
    assert (await telegram.say("/news"))[0].endswith("Новин поки немає — зазирни трохи згодом.")
    await add_news(telegram, "Перша новина про бюджет", "Друга новина про <теги> & знаки", "Третя новина дня")
    await add_news(telegram, "Российская новость для проверки", section="ukr")       # без «своїх» літер: адреса → ru
    await add_news(telegram, "Цены на бензин выросли снова")                          # за /rus/, але ы → ru
    [reply] = await telegram.say("/news 2")
    assert reply.startswith("📰 <b>Свіжі новини</b> · 1–2")
    assert reply.index("Третя") < reply.index("Друга") and "Перша" not in reply and "Российская" not in reply
    assert "Цены" not in reply
    assert "про &lt;теги&gt; &amp; знаки" in reply                                        # двійник прийняв — HTML валідний
    assert '<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/test-3.html">Третя новина дня</a></b>' in reply
    assert "<i>rbc.ua · щойно</i>" in reply and "Новини</i>" not in reply                 # без «категорії» сайту
    assert telegram.labels()[:2] == ["1", "2"]


@pytest.mark.parametrize("text", ["/news 3", "/news/3", "/news3", "/news@news_hub_bot 3", "новини 3", "news 3"])
async def test_news_forgiving_input(telegram: BotHarness, text: str) -> None:
    await add_news(telegram, *(f"Новина номер {n} для перевірки" for n in range(5)))
    [reply] = await telegram.say(text)
    assert reply.startswith("📰 <b>Свіжі новини</b> · 1–3")


async def test_news_bad_count(telegram: BotHarness) -> None:
    for text in ("/news багато", "/news ²"):                                             # isdigit() пропустив би «²»
        assert await telegram.say(text) == ["Напиши, скільки новин показати: /news 5 (від 1 до 10)."]
    assert (await telegram.say("📰 Новини"))[0].startswith("📰 <b>Свіжі новини</b>")


async def test_pagination_edits_the_same_message(telegram: BotHarness) -> None:
    await add_news(telegram, *(f"Новина номер {n:02} для гортання" for n in range(1, 13)))
    [first] = await telegram.say("📰 Новини")
    assert "Новина номер 12" in first and "⬅️ Новіші" not in telegram.labels()
    older = await telegram.press("Старіші ➡️")
    assert older.sent == [] and older.answer is None                                    # те саме повідомлення
    assert older.text.startswith("📰 <b>Свіжі новини</b> · 6–10") and "Новина номер 07" in older.text
    last = await telegram.press("Старіші ➡️")
    assert last.text.startswith("📰 <b>Свіжі новини</b> · 11–12") and "Старіші ➡️" not in telegram.labels()
    back = await telegram.press("⬅️ Новіші")
    assert back.text.startswith("📰 <b>Свіжі новини</b> · 6–10")
    await telegram.press("🔄 Оновити")                                                   # на першу сторінку
    same = await telegram.press("🔄 Оновити")                                            # нічого не змінилось
    assert same.answer == "Нового поки немає"
    assert [p["error"][:33] for m, p in telegram.twin.calls if "error" in p] == ["Bad Request: message is not modif"]


async def test_topic_buttons_filter_the_feed(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%", "Збірна виграла матч у Лісабоні")
    real_llm(analysis("Спорт", "позитивна", "Збірна перемогла"), analysis("Економіка"))
    await telegram.say("/digest")                                       # аналіз обох (спершу найновіша)
    await telegram.say("📰 Новини")
    assert {"🏷 Економіка", "🏷 Спорт"} <= set(telegram.labels())
    only = await telegram.press("🏷 Спорт")
    assert "🏷 Спорт" in only.text.split("\n")[0] and "Збірна" in only.text and "НБУ" not in only.text
    assert "✖️ Усі теми" in telegram.labels()


# --- картка: аналіз і «простіше» --------------------------------------------------------

async def test_card_without_model_is_honest(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%")
    await telegram.say("/news")
    card = await telegram.press("1")
    assert card.text.startswith('<b><a href="https://www.rbc.ua/rus/news/test-1.html">НБУ знизив')
    assert telegram.labels() == ["🤖 Аналіз", "🧒 Поясни простіше", "🧠 Аналіз події", "🔗 Відкрити", "⬅️ До списку",
                                 "⬅️ Меню"]
    result = await telegram.press("🤖 Аналіз")
    assert result.answer == "Аналіз вимкнено" and "Аналіз моделлю вимкнено" in result.text
    assert "GEMINI_API_KEY" in result.text and "Інше" not in result.text
    assert (await telegram.press("⬅️ До списку")).text.startswith("📰 <b>Свіжі новини</b>")


async def test_card_analysis_and_explain_with_model(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%")
    llm = real_llm(analysis(), json.dumps({"text": "Банк зробив кредити дешевшими. Це може пожвавити економіку."},
                                          ensure_ascii=False))
    await telegram.say("/news")
    await telegram.press("1")
    analyzed = await telegram.press("🤖 Аналіз")
    assert analyzed.answer == "Готово"
    assert "🤖 Ставку НБУ знижено" in analyzed.text and "🏷 Економіка · 🟢 позитивна" in analyzed.text
    assert "🔑 НБУ, ставка" in analyzed.text
    simple = await telegram.press("🧒 Поясни простіше")
    assert "🧒 <b>Простіше:</b> Банк зробив кредити дешевшими." in simple.text
    await telegram.press("🧒 Поясни простіше")                                           # з кешу Redis
    assert len(llm.calls) == 2


async def test_api_rate_limit_is_polite_on_buttons(telegram: BotHarness, monkeypatch: pytest.MonkeyPatch) -> None:
    """429 від API — ввічливе вікно «спробуй через N с», і на натискання все одно є відповідь."""
    monkeypatch.setitem(LIMITS, "analyze", (1, 60))
    await add_news(telegram, "НБУ знизив облікову ставку до 13%")
    real_llm(json.dumps({"text": "Банк зробив кредити дешевшими для всіх."}, ensure_ascii=False))
    await telegram.say("/news")
    await telegram.press("1")
    await telegram.press("🧒 Поясни простіше")
    second = await telegram.press("🧒 Поясни простіше")
    assert second.answer == "⏳ Забагато запитів — спробуй через 60 с."
    assert telegram.twin.answers[-1]["show_alert"] == "true"
    # ліміт — на людину (X-Bot-User), а не на весь бот: інший чат може
    await telegram.say("/news", chat_id=2002)
    await telegram.press("1", chat_id=2002)
    assert (await telegram.press("🧒 Поясни простіше", chat_id=2002)).answer is None


async def test_stale_button_is_answered(telegram: BotHarness) -> None:
    await telegram.say("/start")
    message_id = telegram.twin.chat_messages(1001)[-1]["message_id"]
    pressed = await telegram.press_data("old_bot:menu:7", message_id)
    assert pressed.answer == "Ця кнопка застаріла — відкрий меню ще раз."


# --- дайджест ------------------------------------------------------------------------

@pytest.mark.parametrize("model", ["fake", "none"])
async def test_digest_without_model_shows_headlines_and_note(telegram: BotHarness, model: str) -> None:
    app.state.llm = FakeLLM() if model == "fake" else None
    await add_news(telegram, "Новина без аналізу моделлю")
    [reply] = await telegram.say("🧭 Дайджест")
    assert reply.startswith("🧭 <b>Дайджест</b>") and "Аналіз моделлю вимкнено" in reply
    assert "<b>Свіжі заголовки</b>" in reply and "Новина без аналізу моделлю" in reply
    assert "Інше:" not in reply


async def test_digest_with_model_groups_by_topic(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%", "Синоптики прогнозують заморозки")
    real_llm(analysis(), analysis("Суспільство", "негативна", "Синоптики попереджають про заморозки"))
    [reply] = await telegram.say("/digest")
    assert reply.startswith("🧭 <b>Головне зараз</b> · проаналізовано 2 з 2")
    assert "Настрій: 🔴 1 · 🟢 1" in reply
    assert "<b>Економіка</b>\n🟢 <a href=" in reply and "<b>Суспільство</b>" in reply
    async with telegram.factory() as session:
        assert len(await NewsRepository(session).find_unanalyzed(10)) == 0          # аналіз збережено в базі


async def test_daily_digest_button_and_morning_send(telegram: BotHarness) -> None:
    await add_news(telegram, "Новина для ранкового дайджесту")
    await telegram.say("/digest")
    pressed = await telegram.press("⏰ Щодня о 9:00")
    assert pressed.answer == "⏰ Щоранку о 9:00 надішлю дайджест"
    assert "🔕 Не надсилати щоранку (9:00)" in telegram.labels()
    morning = MorningDigest(telegram.bot, telegram.factory, None)
    nine = datetime(2026, 12, 10, 9, 0, tzinfo=KYIV)
    assert await morning(nine.replace(hour=8)) == 0                                     # ще не час
    assert await morning(nine) == 1
    assert telegram.twin.sent(1001)[-1].startswith("☀️ <b>Доброго ранку!</b>")
    assert await morning(nine.replace(minute=30)) == 0                                  # сьогодні вже надіслано
    telegram.twin.blocked.add(1001)
    assert await morning(nine.replace(day=11)) == 0                                     # заблокував бота
    async with telegram.factory() as session:
        row = await ChatSettingsRepository(session).get(1001)
        assert row is not None and row.digest_enabled is False


# --- пошук і питання ------------------------------------------------------------------

async def test_search_with_button_and_command(telegram: BotHarness) -> None:
    await add_news(telegram, "Уряд затвердив бюджет на рік", "Погода на вихідні")
    prompt = await telegram.say("🔎 Пошук")
    assert prompt[0].startswith("🔎 Напиши слово") and telegram.labels() == ["✖️ Скасувати"]
    [found] = await telegram.say("бюджет")                                               # наступне повідомлення
    assert found.startswith("🔎 <b>Пошук:</b> «бюджет»") and "Погода" not in found
    assert (await telegram.press("1")).text.startswith("<b><a href=")
    assert (await telegram.say("/search футбол"))[0].endswith("коротшу основу: «гривн».")


async def test_ask_without_model_shows_found_news(telegram: BotHarness) -> None:
    await add_news(telegram, "Уряд затвердив бюджет на рік")
    [reply] = await telegram.say("Що з бюджетом?")                                       # знак питання — це питання
    assert reply.startswith("💬 <b>Питання:</b> <i>Що з бюджетом?</i>")
    assert "Аналіз моделлю вимкнено" in reply and "<b>Ось що знайшов у новинах</b>" in reply
    assert "Уряд затвердив бюджет" in reply


async def test_ask_with_model_answers_with_sources(telegram: BotHarness) -> None:
    await add_news(telegram, "Уряд затвердив бюджет на рік", "Погода на вихідні")
    real_llm(json.dumps({"answer": "Уряд затвердив бюджет на наступний рік.", "sources": [1, 999]}))
    await telegram.say("💬 Запитати")
    [reply] = await telegram.say("Що з бюджетом")                                        # у стані — без «?»
    assert "Уряд затвердив бюджет на наступний рік." in reply and "<b>Джерела</b>" in reply
    assert reply.count("<a href=") == 1                                                  # id 999 моделі не повірили



# --- модель не відповіла: людям — коротко, з кнопкою повтору; нутрощі провайдера — лише в лог ---------------

DOWN = LLMUnavailable("моделі Gemini зараз недоступні")


async def test_card_llm_down_offers_retry(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%")
    real_llm(DOWN, analysis())
    await telegram.say("/news")
    await telegram.press("1")
    failed = await telegram.press("🤖 Аналіз")
    assert failed.text == "🤖 Аналіз зараз недоступний — спробуй за хвилину."
    assert failed.answer == "Модель не відповіла" and "Gemini" not in failed.text
    assert telegram.labels() == ["🔄 Спробувати ще", "⬅️ До новини", "⬅️ Меню"]
    again = await telegram.press("🔄 Спробувати ще")
    assert again.answer == "Готово" and "🤖 Ставку НБУ знижено" in again.text


async def test_digest_llm_down_is_short(telegram: BotHarness) -> None:
    await add_news(telegram, "НБУ знизив облікову ставку до 13%")
    real_llm(DOWN)
    [reply] = await telegram.say("/digest")
    assert "<i>🤖 Аналіз зараз недоступний — спробуй за хвилину.</i>" in reply
    assert "Gemini" not in reply and "провайдер" not in reply and "НБУ знизив" in reply
    assert "🔄 Спробувати ще" in telegram.labels()


async def test_ask_llm_down_retry_keeps_question(telegram: BotHarness) -> None:
    await add_news(telegram, "Уряд затвердив бюджет на рік")
    real_llm(DOWN, json.dumps({"answer": "Уряд затвердив бюджет.", "sources": [1]}))
    [reply] = await telegram.say("Що з бюджетом?")
    assert reply == "🤖 Аналіз зараз недоступний — спробуй за хвилину."
    again = await telegram.press("🔄 Спробувати ще")                   # питання чекало в даних FSM
    assert again.text.startswith("💬 <b>Питання:</b> <i>Що з бюджетом?</i>") and "Уряд затвердив бюджет." in again.text


async def test_api_502_detail_not_shown(telegram: BotHarness) -> None:
    """Загальний обробник: 502/503 — фраза без detail (у detail внутрішні причини)."""
    from news_hub.bot.client import ApiError
    from news_hub.bot.handlers import api_error_text
    assert api_error_text(ApiError(502, "провайдер LLM недоступний: x")) == \
        "😕 Сервіс зараз не відповідає — спробуй за хвилину."
    assert "x" not in api_error_text(ApiError(503, "LLM тимчасово вимкнено: x"))

# --- підписки ---------------------------------------------------------------------------

async def test_subscription_commands(telegram: BotHarness) -> None:
    assert await telegram.say("/subscribe Бюджет") == ["✅ Підписка на «бюджет»"]
    assert await telegram.say("/subscribe бюджет") == ["Підписка на «бюджет» уже є"]
    for bad in ("/subscribe", "/subscribe а", "/subscribe <b>", "/subscribe два слова"):
        assert (await telegram.say(bad))[0].startswith("Використання: /subscribe")
    [listing] = await telegram.say("/subscriptions")
    assert "• бюджет" in listing and telegram.labels() == ["❌ бюджет", "➕ Додати", "➕ Тема своїми словами", "⬅️ Меню"]
    assert (await telegram.say("/subscriptions", chat_id=2002))[0].endswith("наприклад, «бюджет».")
    assert await telegram.say("/unsubscribe бюджет") == ["Підписку на «бюджет» скасовано"]
    assert await telegram.say("/unsubscribe бюджет") == ["Такої підписки немає"]


async def test_subscription_buttons_and_form(telegram: BotHarness) -> None:
    await telegram.say("🔔 Підписки")
    prompt = await telegram.press("➕ Додати")
    assert prompt.text.startswith("🔔 Напиши одне слово")
    assert (await telegram.say("два слова"))[0].startswith("Це не схоже на одне слово")   # стан лишається
    [added] = await telegram.say("Бюджет")
    assert added.startswith("✅ Підписка на «бюджет»") and "• бюджет" in added
    removed = await telegram.press("❌ бюджет")
    assert removed.answer == "Підписку на «бюджет» скасовано" and "Поки жодної" in removed.text


async def test_menu_button_leaves_the_form(telegram: BotHarness) -> None:
    """Бот чекає слово, а людина натиснула «📰 Новини» — це не слово для підписки, а перехід (SkipHandler)."""
    await telegram.say("🔔 Підписки")
    await telegram.press("➕ Додати")
    [news] = await telegram.say("📰 Новини")
    assert news.startswith("📰 <b>Свіжі новини</b>")
    [after] = await telegram.say("бюджет")                                               # стану вже немає
    assert after.startswith("🤔 Не зрозумів")
    async with telegram.factory() as session:
        assert await SubscriptionRepository(session).for_chat(1001) == []


async def test_cancel_button_leaves_the_form(telegram: BotHarness) -> None:
    await telegram.say("🔎 Пошук")
    cancelled = await telegram.press("✖️ Скасувати")
    assert cancelled.answer == "Скасовано" and cancelled.text.startswith("🏠 <b>Головне меню</b>")
    assert (await telegram.say("бюджет"))[0].startswith("🤔 Не зрозумів")


async def test_subscription_limit(telegram: BotHarness) -> None:
    replies = [await telegram.say(f"/subscribe слово{number}") for number in range(10)]
    assert all(reply == [f"✅ Підписка на «слово{n}»"] for n, reply in enumerate(replies)), replies
    last = await telegram.say("/subscribe одинадцяте")
    assert last and last[0].startswith("Не більше 10 підписок"), last
    async with telegram.factory() as session:
        assert len(await SubscriptionRepository(session).for_chat(1001)) == 10


async def test_group_chat_id_fits(telegram: BotHarness) -> None:
    """Групи в Telegram мають id на кшталт -1001234567890 — більше за 32 біти (у PostgreSQL це BIGINT)."""
    group = -1001234567890
    assert await telegram.say("/subscribe бюджет", chat_id=group) == ["✅ Підписка на «бюджет»"]
    async with telegram.factory() as session:
        assert await SubscriptionRepository(session).by_chat() == {group: ["бюджет"]}


# --- статистика, ліміт бота, адмін ---------------------------------------------------------

async def test_stats_screen(telegram: BotHarness) -> None:
    await add_news(telegram, "Новина для статистики номер один")
    [reply] = await telegram.say("📊 Статистика")
    assert reply.startswith("📊 <b>Статистика</b>") and "Усього новин: <b>1</b>" in reply
    assert "Мови: українською 1" in reply and "Джерела: rbc.ua 1" in reply


async def test_rate_limit_answers_once(telegram: BotHarness) -> None:
    replies = [await telegram.say("/help") for _ in range(22)]
    assert all(len(r) == 1 and r[0].startswith("<b>Що я вмію</b>") for r in replies[:20])
    assert replies[20] == ["⏳ Забагато запитів: 20 за 60 с. Спробуй через 60 с."]
    assert replies[21] == []                                                    # далі — мовчки
    assert (await telegram.say("/help", chat_id=2002))[0].startswith("<b>Що я вмію</b>")   # інших не зачепило


async def test_scrape_is_admin_only(telegram: BotHarness) -> None:
    await telegram.say("/subscribe зеленський", chat_id=2002)
    assert await telegram.say("/scrape snapshot", chat_id=2002) == ["Ця команда — лише для адміністратора."]
    [reply] = await telegram.say("/scrape snapshot")                           # 1001 — адмін
    valid, rejected = validate_news(load_snapshot())
    assert reply == f"Зібрано: 168, нових: {len(valid)}, відхилено: {len(rejected)}"
    [notice] = telegram.twin.sent(2002)[-1:]                                   # сповіщення надіслав API
    assert notice.startswith("🔔 Нові новини за підписками (зеленський):")


async def test_scrape_uses_the_same_rate_limit_as_api(telegram: BotHarness, monkeypatch: pytest.MonkeyPatch) -> None:
    """Збір — дорога дія, з якого б входу він не прийшов: бот іде через той самий API і той самий LIMITS."""
    monkeypatch.setitem(LIMITS, "scrape", (1, 60))
    [first] = await telegram.say("/scrape snapshot")
    assert first.startswith("Зібрано: 168")
    assert await telegram.say("/scrape snapshot") == ["⏳ Забагато запитів — спробуй через 60 с."]


async def test_admin_scrape_button_shows_progress(telegram: BotHarness) -> None:
    assert await telegram.say("🛠 Адмін", chat_id=2002) == ["🔒 Цей розділ — лише для адміністратора."]
    [panel] = await telegram.say("🛠 Адмін")
    assert panel.startswith("🛠 <b>Адмін</b>") and "Модель: вимкнена" in panel
    pressed = await telegram.press("📦 Зі знімка")
    assert pressed.answer == "Збір запущено"
    valid, _ = validate_news(load_snapshot())
    assert pressed.text.startswith(f"🛠 <b>Адмін</b>\n\n✅ Зібрано: 168, нових: {len(valid)}")
    edits = telegram.twin.edits(1001)
    assert any(text.startswith("🛠 <b>Адмін</b>\n\n⏳ Збираю новини…") for text in edits)


async def test_admin_sources_buttons(telegram: BotHarness) -> None:
    await telegram.say("🛠 Адмін")
    listing = await telegram.press("📡 RSS-джерела")
    assert "Джерел немає" in listing.text
    await telegram.press("➕ Додати джерело")
    [refused] = await telegram.say("http://10.0.0.5/rss")
    assert "❌ Не додано: заборонена адреса" in refused
    await telegram.press("➕ Додати джерело")
    [added] = await telegram.say("https://www.pravda.com.ua/rss/view_news/")
    assert "✅ Додано: pravda.com.ua" in added and "1. <a href=" in added
    deleted = await telegram.press("🗑")
    assert deleted.answer == "🗑 Джерело видалено" and "Джерел немає" in deleted.text


async def test_api_down_is_explained(telegram: BotHarness) -> None:
    from news_hub.bot.client import NewsHubClient
    from news_hub.bot.factory import create_dispatcher
    down = NewsHubClient("http://127.0.0.1:9")                                   # тут ніхто не слухає
    telegram.dp = create_dispatcher(down, telegram.redis, frozenset())          # type: ignore[arg-type]
    try:
        assert await telegram.say("📊 Статистика") == ["😕 Сервер новин зараз недоступний. Спробуй трохи пізніше."]
    finally:
        await down.aclose()


async def test_profile_and_allowed_updates(telegram: BotHarness) -> None:
    await setup_bot_profile(telegram.bot)
    profile = telegram.twin.profile
    assert profile["description"].startswith("Свіжі новини з українських сайтів")
    assert profile["short_description"] == "Свіжі українські новини, дайджест і підписки на слова"
    assert {"command": "news", "description": "Свіжі новини"} in profile["commands"]
    assert profile["menu_button"] == {"type": "commands"}
    assert set(allowed_updates(telegram.dp)) == {"message", "callback_query"}  # без callback_query кнопки мовчать
    await setup_bot_profile(telegram.bot, "https://news.example/app")
    assert telegram.twin.profile["menu_button"]["web_app"] == {"url": "https://news.example/app"}
