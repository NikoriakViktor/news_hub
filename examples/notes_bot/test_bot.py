"""Бот проти двійника Telegram і справжнього API (ASGITransport): мережі немає."""
import httpx

import bot as notes_bot
from api import app
from conftest import Harness


async def test_start_shows_menu(harness: Harness) -> None:
    replies = await harness.say("/start")
    assert replies[0].startswith("Привіт!")
    assert harness.labels() == ["➕ Нова нотатка", "📝 Мої нотатки", "❓ Допомога"]
    assert "збережу" in (await harness.say("❓ Допомога"))[0]
    assert "наступним повідомленням" in (await harness.say("➕ Нова нотатка"))[0]


async def test_text_is_saved_and_listed(harness: Harness) -> None:
    assert (await harness.say("Купити <молоко>"))[0].startswith("✅ Збережено")
    await harness.say("Подзвонити мамі")
    listing = (await harness.say("📝 Мої нотатки"))[0]
    assert "<b>1.</b> Подзвонити мамі" in listing and "<b>2.</b> Купити &lt;молоко&gt;" in listing
    assert harness.labels() == ["✏️ 1", "🗑 1", "✏️ 2", "🗑 2"]
    assert (await harness.say("/notes"))[0] == listing
    assert "Нотаток поки немає" in (await harness.say("/notes", chat_id=2002))[0]   # чужих не видно


async def test_long_list_is_capped(harness: Harness) -> None:
    for n in range(notes_bot.SHOW + 2):
        await harness.say(f"нотатка {n}")
    listing = (await harness.say("📝 Мої нотатки"))[0]
    assert f"Показано {notes_bot.SHOW} найновіших" in listing and "нотатка 0" not in listing
    assert len(harness.labels()) == 2 * notes_bot.SHOW


async def test_edit_waits_for_next_message(harness: Harness) -> None:
    await harness.say("стара")
    await harness.say("📝 Мої нотатки")
    await harness.press("✏️ 1")
    assert harness.last()["text"] == "Напиши новий текст нотатки." and harness.labels() == ["✖️ Скасувати"]
    replies = await harness.say("нова")
    assert replies[0] == "✏️ Змінено." and "<b>1.</b> нова" in replies[1]
    assert (await harness.say("ще одна"))[0].startswith("✅ Збережено")       # стан скинуто: це вже нова нотатка
    assert "<b>2.</b> нова" in (await harness.say("📝 Мої нотатки"))[0]


async def test_cancel_edit(harness: Harness) -> None:
    await harness.say("лишається")
    await harness.say("📝 Мої нотатки")
    await harness.press("✏️ 1")
    assert (await harness.press("✖️ Скасувати"))["text"] == "Скасовано"
    assert (await harness.say("окрема"))[0].startswith("✅ Збережено")             # не правка, а нова нотатка
    assert "<b>2.</b> лишається" in (await harness.say("📝 Мої нотатки"))[0]


async def test_menu_button_leaves_edit(harness: Harness) -> None:
    await harness.say("перша")
    await harness.say("📝 Мої нотатки")
    await harness.press("✏️ 1")
    await harness.say("📝 Мої нотатки")                     # передумали — натиснули меню
    assert (await harness.say("друга"))[0].startswith("✅ Збережено")


async def test_delete_refreshes_list(harness: Harness) -> None:
    await harness.say("перша")
    await harness.say("друга")
    await harness.say("📝 Мої нотатки")
    assert (await harness.press("🗑 1"))["text"] == "🗑 Видалено"
    assert harness.twin.edits(1001)[-1].endswith("<b>1.</b> перша")             # той самий екран, оновлений
    assert harness.labels() == ["✏️ 1", "🗑 1"]
    await harness.press("🗑 1")
    assert "Нотаток поки немає" in harness.twin.edits(1001)[-1]


async def test_deleted_twice_is_polite(harness: Harness) -> None:
    await harness.say("одна")
    await harness.say("📝 Мої нотатки")
    data = harness.twin.buttons(harness.last())[1]["callback_data"]   # «🗑 1» — запам'ятали до натискання
    await harness.press("🗑 1")
    await harness.feed(harness.twin.make_callback(data, 1001, harness.last()["message_id"]))  # стара кнопка ще раз
    answer = harness.twin.answers[-1]
    assert answer["text"] == "🤷 Такої нотатки вже немає." and answer["show_alert"] in (True, "true")


async def test_api_down_is_polite(harness: Harness) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    notes_bot.dp["api"] = notes_bot.NotesApi("http://notes", "k", transport=httpx.MockTransport(refuse))
    replies = await harness.say("не збережеться")
    assert replies == ["😕 Сервер нотаток зараз недоступний — спробуй трохи пізніше."]
    assert "Traceback" not in "".join(harness.twin.sent())


async def test_wrong_key_is_polite(harness: Harness) -> None:
    notes_bot.dp["api"] = notes_bot.NotesApi("http://notes", "wrong",
                                             transport=httpx.ASGITransport(app=app))
    assert (await harness.say("x"))[0] == "😕 Щось пішло не так — спробуй ще раз."


def test_allowed_updates_resolved() -> None:
    assert set(notes_bot.dp.resolve_used_update_types()) == {"message", "callback_query"}
