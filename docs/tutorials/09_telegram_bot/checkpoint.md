---
title: "Завдання з aiogram: кнопка телеграм бота від А до Я"
description: "Практика телеграм бота на aiogram: перевірка проєкту без токена, шлях натискання кнопки до бази, дві навмисні поломки і власна кнопка «Відписатися»."
---

# Завдання з aiogram: кнопка телеграм бота від А до Я

**Коротко.** Щоб закріпити aiogram, простеж одну кнопку від натискання до запису в базі, потім зламай бота двома способами й подивися, які тести це помітять. Після цього додай власну кнопку «Відписатися» під сповіщенням. Токен для завдань не потрібен.

> **Що ти перевіриш.** Що крок справді робочий: тести, mypy, бот проти двійника. Потім розбереш одну кнопку від натискання до бази, зламаєш бота двома способами і подивишся, які тести це ловлять, і нарешті сам додаси кнопку «Відписатися» під сповіщенням.

## Перевір, що крок робочий { #check }

З папки `steps/09_telegram_bot`:

```text
$ pytest -q -p no:cacheprovider
...
600 passed, 2 deselected in 41.87s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

`2 deselected` — живі тести LLM (`tests/live/`, лише `pytest -m llm`). У кроці 8 тестів було 322; додалося 278. Де саме:

| Файл | Що перевіряє | Тестів |
|---|---|---|
| `tests/unit/test_bot_formatting.py` | правила HTML двійника; екранування; `link` з лапками в URL; розріз між рядками (і що розріз кожні N символів ламає розмітку); слова підписки; збіги; налаштування бота | 33 |
| `tests/unit/test_bot_input.py` | `parse_input`: команда, кнопка, слово; `news_count`; час «15 хв тому» | 38 |
| `tests/integration/test_bot.py` | екрани й кнопки через `dp.feed_update`: ім'я з `<` і `&`, стрічка й гортання в тому самому повідомленні, підписки й форма, ліміт 10, rate limit, `/scrape` лише адміну й під лімітом API, недоступний API, профіль бота й `allowed_updates` | 41 |
| `tests/integration/test_notify.py` | через API: сповіщення один раз, заблокований чат (403) втрачає підписки, 429 → `retry_after`, розбиття на частини, фонова задача, без бота нічого не ламається | 6 |
| `tests/integration/test_telegram_webhook.py` | webhook: секрет, 401 (зокрема з JWT адміна), 400, 503 без бота, кнопка через webhook; `lifespan` ставить webhook і не видаляє його | 8 |
| `tests/integration/test_bot_api.py` | ролі `bot`/`admin` на службових ендпоінтах, `X-Bot-User`, збирач за розкладом і цикл розкладу | 12 |
| `tests/unit/test_security.py` (+4) | `BOT_ADMIN_IDS` — частина `AdminSettings`; без адмін-доступу API, не число, не ASCII-цифри → помилка при старті | 22 |
| `test_admin_api.py` (+13), `test_search_world.py`, `test_events_top.py`, `test_topics_events.py`, `test_analytics.py`, `test_descriptions.py`, `test_live.py`, `test_search_sources.py`, `test_lead.py`, `test_event_rank.py`, `test_models.py` (+6), `test_llm.py` (+2) | пошук, події, теми, аналітика, описи, WebSocket, Mini App | решта |

Ті самі тести на PostgreSQL і Redis — `TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test TEST_REDIS_URL=redis://localhost:6379/15 pytest` (як у кроці 8). Лише там `chat_id` групи (`-1001234567890`) перевіряється на справжньому `BIGINT`: SQLite зберігає будь-яке ціле.

## Чекліст { #checklist }

- [ ] Двійник, API і `python -m news_hub.bot` з `API_URL`, `BOT_TOKEN=123456:TEST-TOKEN`, `TELEGRAM_API_URL`: `/news` через `/_twin/say` → `📰 <b>Свіжі новини</b>` і «Новин поки немає — зазирни трохи згодом.» ([розділ 5](polling_webhook.md#polling-run)).
- [ ] Бот без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` не стартує: «Бот підписує запити до API ключем JWT_SECRET…».
- [ ] `/scrape snapshot` від адміна (`BOT_ADMIN_IDS`) → `Зібрано: 168, нових: 168, відхилено: 0`; від інших → `Ця команда — лише для адміністратора.`
- [ ] У журналі бота кожен екран — HTTP-запити до API (`GET /api/events`, `GET /api/news/stats`).
- [ ] `/start` з `first_name` `<Олена & Ко>` → `Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋`, двійник прийняв повідомлення.
- [ ] `/subscribe Зеленськ`, потім `POST /api/scrape` зі знімком → одне сповіщення `🔔 Нові новини за підписками (зеленськ):`; повторний збір → нового сповіщення немає.
- [ ] `GET /api/subscriptions/{chat_id}` без токена → `401`, з токеном адміна → `403`.
- [ ] `SCRAPE_INTERVAL_MINUTES=2` → API не стартує; `15` → збирач працює раз на інтервал.
- [ ] uvicorn з `TELEGRAM_WEBHOOK_URL` і `TELEGRAM_WEBHOOK_SECRET`: `getWebhookInfo` показує адресу; запит без заголовка → `401`; після зупинки webhook лишається.
- [ ] Можеш пояснити, чому webhook відповідає `200` до того, як бот обробив update.

## Типові помилки { #mistakes }

| Симптом | Причина | Що зробити |
|---|---|---|
| `Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL`, вихід з кодом 1 | `python -m news_hub.bot` без `BOT_TOKEN` | задай токен; без мережі — двійник і `TELEGRAM_API_URL` |
| `Бот підписує запити до API ключем JWT_SECRET: …` | polling-бот без адмінки | ті самі `JWT_SECRET` і `ADMIN_PASSWORD_HASH`, що й в API |
| бот відповідає «😕 Сервер новин зараз недоступний», у журналі `API відповів 0: API недоступний: ConnectError` | API не запущено або `API_URL` вказує не туди | запусти API; у контейнерах — `API_URL=http://api:8000`, не `127.0.0.1` |
| `RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://`, потім `Application startup failed. Exiting.` | webhook на `http://` без `TELEGRAM_API_URL` | `https://` на сервері; `http://` — лише з двійником або локальним Bot API server |
| `RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів …` | секрету немає, він короткий або з пробілом | `python -c 'import secrets; print(secrets.token_urlsafe(48))'` |
| `RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні` | адмінів бота задано, а `JWT_SECRET` і `ADMIN_PASSWORD_HASH` — ні | `python -m news_hub.security` і обидва рядки в середовище; адмін один для API і бота |
| `RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому` | у списку `@username` чи інший не числовий запис | числовий `user_id` (його показує, наприклад, журнал `/scrape від не-адміна …`) |
| `RuntimeError: SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на 5 хв` | інтервал менший за 5 хвилин | 5 або більше; 0 чи порожньо — збирач вимкнено |
| бот мовчить, у журналі `TelegramBadRequest: … can't parse entities` | у HTML потрапив чужий текст без `esc` | `esc` / `link` для всього, що прийшло ззовні ([розділ 2](html_replies.md)) |
| `RuntimeError: Router is already attached to <Dispatcher …>` | роутер — змінна модуля, а диспетчерів два (API і тест) | новий роутер на кожен диспетчер: `build_router()` |
| бот відповідає «🤔 Не зрозумів» на кожну команду | `F.text` зареєстровано раніше за дії | `F.text` — останнім у `build_router()` ([практика](#modify)) |
| inline-кнопки «мовчать», на них крутиться годинник | у `allowed_updates` немає `callback_query` або handler не відповідає `answerCallbackQuery` | `allowed_updates(dp)` з диспетчера; `show` завжди викликає `event.answer` |
| `POST /api/telegram/webhook` → `503 бот вимкнений або працює через polling` | немає `BOT_TOKEN` або `TELEGRAM_WEBHOOK_URL` / секрету | це не помилка: ендпоінт працює лише в режимі webhook |
| `getUpdates` → `409 Conflict: can't use getUpdates method while webhook is active` | webhook увімкнено, а хтось питає polling | `python -m news_hub.bot` видаляє webhook сам; на сервері після цього треба перезапустити застосунок, щоб `lifespan` знову поставив webhook |
| сервер перестав отримувати update після того, як хтось запустив polling з тим самим токеном | polling викликав `deleteWebhook` | один токен — один режим; для розробки — окремий тестовий бот від @BotFather |

## Практика { #practice }

### Розібраний приклад: кнопка «❌ слово» на екрані підписок { #worked-example }

Задача: людина бачить свої підписки і прибирає одну натисканням кнопки, без команди `/unsubscribe бюджет`. Ця кнопка вже є в коді; розберемо, як вона влаштована від натискання до бази.

**1. Що несе кнопка.** У `callback_data` — до 64 байтів. Слово туди класти не можна: 40 кириличних літер — це 80 байтів. Тому кнопка несе лише **id підписки**:

```python title="news_hub/bot/keyboards.py (фрагмент)"
class Unsub(CallbackData, prefix="un"):
    id: int
```

`Unsub(id=3).pack()` дає `un:3`.

**2. Де з'являється кнопка.** Екран підписок у `views.py` будує кнопку для кожної підписки з `GET /api/subscriptions/{chat_id}`:

```python title="news_hub/bot/views.py (фрагмент subscriptions_view)"
    buttons = [button(f"❌ {s.keyword}", Unsub(id=s.id)) for s in subs]
```

**3. Що робить натискання.** Handler отримує вже розібраний `callback_data: Unsub`, перевіряє, що така підписка **цього чату** ще є, і видаляє її через API:

```python title="news_hub/bot/handlers.py (фрагмент)"
async def on_unsubscribe(callback: CallbackQuery, callback_data: Unsub, api: UserApi) -> None:
    chat_id = chat_of(callback)
    found = [s for s in await api.subscriptions(chat_id) if s.id == callback_data.id]
    if not found:
        await show(callback, await subs_screen(api, chat_id), "Цієї підписки вже немає")
        return
    await api.unsubscribe(chat_id, callback_data.id)
    await show(callback, await subs_screen(api, chat_id), f"Підписку на «{found[0].keyword}» скасовано")
```

- `chat_of(callback)` — чат, **де** натиснули кнопку. Чужу підписку з тим самим id цей чат не видалить: API шукає підписку лише серед підписок свого `chat_id` і відповідає `404`;
- кнопка могла «застаріти» (людина вже видалила підписку командою), тому спершу перевірка, а не одразу `DELETE`;
- `show` змінює те саме повідомлення і відповідає на натискання спливним текстом.

**4. Реєстрація** — серед callback-handlers у `build_router()`: `router.callback_query(Unsub.filter())(on_unsubscribe)`.

Вивід [`unsubscribe_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/unsubscribe_demo.py):

```text
['✅ Підписка на «бюджет»']
"🔔 <b>Підписки</b>\nНапишу сам, щойно з'явиться новина з цими словами:\n• бюджет"
[('❌ бюджет', 'un:1'), ('➕ Додати', 'nav:sub_add'), ('➕ Тема своїми словами', 'nav:topic_add'), ('⬅️ Меню', 'nav:menu')]
answer: Підписку на «бюджет» скасовано
'🔔 <b>Підписки</b>\nПоки жодної. Натисни «➕ Додати» і напиши слово — наприклад, «бюджет».'
```

Тести підписок (`test_subscription_commands`, `test_subscription_buttons_and_form`, `test_subscription_limit`):

```text
$ pytest -q tests/integration/test_bot.py -k subscription
3 passed, 38 deselected in 1.46s
```

### Зміни приклад { #modify }

1. У `build_router()` перенеси `router.message(F.text)(unknown)` на самий початок, одразу після `router = Router(...)`. Що відповість бот на `/help`, `/subscribe бюджет`, «📰 Новини»? Скільки тестів `test_bot.py` впаде?
2. У `show` (`handlers.py`) прибери останній рядок `await event.answer(toast)`. Натисни «Старіші ➡️» під стрічкою. Що побачить людина і що скажуть тести?

??? success "Що покаже запуск"

    1. На всі три — підказка, жодна дія не спрацювала:

        ```text
        '/help'                → ['🤔 Не зрозумів «/help».']
        '/subscribe бюджет'    → ['🤔 Не зрозумів «/subscribe бюджет».']
        '📰 Новини'             → ['🤔 Не зрозумів «📰 Новини».']
        ```

        `F.text` пропускає будь-який текст, зокрема команди й кнопки меню, а aiogram бере **перший** handler, чий фільтр підійшов. У `test_bot.py` — `37 failed, 4 passed`.

    2. Повідомлення зміниться (`editMessageText` спрацює), але Telegram не отримає `answerCallbackQuery`, і на кнопці крутитиметься годинник, доки не мине тайм-аут. Тестовий `BotHarness.press` ловить це одразу:

        ```text
        AssertionError: на натискання має бути рівно одна відповідь: []
        ```

        Інтеграційні тести: `21 failed, 261 passed` — падає кожен тест, що натискає кнопку, зокрема `test_button_press_through_webhook`. У незміненому коді на те саме натискання двійник записує `{'sendMessage': 2, 'editMessageText': 1, 'answerCallbackQuery': 1}`.

### Спробуй самостійно: кнопка «Відписатися» під сповіщенням { #unsubscribe-button }

На екрані підписок кнопка «❌ слово» вже є (розібраний приклад вище). А під **сповіщенням** `🔔 Нові новини за підписками (бюджет):` кнопок немає: щоб відписатися, людина мусить іти в меню. Додай під сповіщенням inline-кнопку «Відписатися від «бюджет»».

**Підказки:**

- сповіщення надсилає не бот, а API (`notify.py`, `_send`): `build_messages` повертає лише текст. Кнопки доведеться передати в `bot.send_message(..., reply_markup=...)` — і лише під **останньою** частиною, як у `answer_lines`;
- `notify_subscribers` знає `chat_id` і слова, але не id підписок: подумай, чи брати id з `SubscriptionRepository`, чи використати вже готовий `Unsub`.

**Критерії перевірки:**

- `callback_data` не довше за 64 байти; у ньому id, а не слово;
- натискання від **іншого** чату не видаляє чужу підписку (`chat_of(callback)`);
- кнопка обробляється тим самим `on_unsubscribe`, без копії логіки;
- двійник отримує `answerCallbackQuery`;
- тест у `tests/integration/test_notify.py`: збір → сповіщення з кнопкою → `press` → підписки немає, повторний збір не сповіщає.

### Знайди помилку { #find-bug }

Handler привітання і його тест (тест зелений):

```python
async def cmd_start(message: Message) -> None:
    user = message.from_user
    await message.answer(f"Привіт, <b>{user.first_name}</b>!\n\nПросто напиши своє запитання.")


async def test_start_greets_user(telegram: BotHarness) -> None:
    [reply] = await telegram.say("/start", first_name="Олена")
    assert "Привіт, <b>Олена</b>!" in reply
```

Кому бот не відповість ніколи? Вивід такого привітання проти двійника ([`html_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/html_demo.py)):

```text
'Олена'       : надіслано
'<Олена>'     : TelegramBadRequest: Bad Request: can't parse entities: unexpected character at byte offset 11
'Tom & Jerry' : TelegramBadRequest: Bad Request: can't parse entities: unsupported entity at byte offset 15
```

??? success "Відповідь"

    Ім'я вставлено в HTML без екранування. Для Telegram `<` і `&` поза тегом — зламана розмітка, і він відхиляє все повідомлення. Бот мовчить, а користувач не розуміє чому. Тест перевіряв лише «звичайне» ім'я: даних, які ламають розмітку, у ньому не було.

    Виправлення — `esc(name)` (`html.escape`) для всього, що прийшло ззовні; у `news_hub` це робить `greeting` у `views.py`. Тест — `test_start_shows_menu_and_escapes_user_name`: ім'я `<Олена & Ко>`, а двійник, як Telegram, не пропустить невалідну розмітку.

    Друга проблема: `message.from_user` може бути `None` (повідомлення від імені каналу), і тоді `user.first_name` — `AttributeError`. У `news_hub` — `user_name(message)`: `message.from_user.first_name if message.from_user else "друже"`; `mypy --strict` не пропустив би версію без перевірки.

## Підсумок { #summary }

| Поняття | Що запам'ятати |
|---|---|
| Бот — клієнт API | жодного SQL у `bot/`; `UserApi` від імені людини, токени ролей `bot`/`admin`, `X-Bot-User` |
| `Bot` / `Dispatcher` / `Router` | клієнт Bot API / маршрутизація update / набір handlers; роутер — новий на кожен диспетчер (`build_router()`) |
| Порядок handlers | стани FSM → дії (`Act`) → `F.text`; перший, чий фільтр підійшов |
| Middleware | outer — до маршрутизації (ліміт 20 за 60 с), inner — перед handler (`api`, `is_admin`) |
| Кнопки | `CallbackData` з id ≤ 64 байти; натискання — `editMessageText` того самого повідомлення + `answerCallbackQuery` |
| HTML | усе ззовні — `esc` / `link`; ділити між рядками, ≤ 4096 |
| Сповіщення | лише нові новини (`insert_new` + `RETURNING`); після COMMIT, у фоні; 403 → видалити підписки; 429 → `retry_after` |
| Збирач | `run_schedule` у `lifespan`; слот `SET collector:slot NX EX`; `SCRAPE_INTERVAL_MINUTES` ≥ 5 |
| Polling / webhook | розробка / сервер; одночасно — ні (`409`); webhook: `https`, секрет у заголовку, `compare_digest`, `200` одразу |
| Тести | двійник Bot API: записує виклики, відтворює правила; справжній токен не потрібен |

## Самоперевірка { #self-check }

1. Чому `F.text` реєструють останнім, а порядок решти дій не важливий?
2. Що станеться з update, якщо webhook відповідатиме Telegram через 2 хвилини?
3. Навіщо розсилці `insert_new`, якщо є `add_many`?
4. Користувач заблокував бота. Що буде після наступного збору, а що — після ще одного?
5. Чому бот у режимі webhook не видаляє webhook при зупинці?
6. Чому `POST /api/telegram/webhook` у `PUBLIC`, а не під `AdminDep`? Що його захищає?
7. Що перевіряє двійник Telegram, а чого він перевірити не може?
8. Чому `BOT_ADMIN_IDS` читає `load_admin_settings`, а не `load_bot_settings`?
9. Чому бот не відкриває базу, а збирач за розкладом — відкриває?

??? success "Відповіді"

    1. aiogram бере перший handler, чий фільтр підійшов. `F.text` підходить до будь-якого тексту, зокрема до `/start` і кнопок меню. Фільтри дій (`Act`) між собою не перетинаються, тому їхній порядок не важливий.
    2. Telegram вважатиме доставку невдалою і надсилатиме update повторно — бот відповів би кілька разів. Тому `200` — одразу, а обробка — у фоні (`BackgroundTasks`).
    3. `add_many` повертає лише кількість. Для розсилки потрібно знати, **які саме** новини нові, інакше повторний збір тих самих новин знову сповістив би всіх.
    4. Перший збір: `sendMessage` → `403` → підписки чату видалено (`remove_chat`). Другий: чату немає серед підписок, запитів до нього немає.
    5. Під час перезапуску новий процес уже зареєстрував webhook. Старий, видаляючи його при зупинці, лишив би бота без update.
    6. У Telegram немає нашого JWT. Захист — секретний заголовок `X-Telegram-Bot-Api-Secret-Token`, який ми самі передали в `setWebhook`; порівняння — `compare_digest`, до розбору тіла. Тест `test_wrong_secret_is_401` перевіряє, що JWT адміна тут нічого не дає.
    7. Перевіряє формат викликів бота: метод, чат, текст, HTML за правилами документації, ліміт 4096, кнопки, `editMessageText` і «message is not modified», реакцію на `401` / `403` / `429` / `409`. Не перевіряє справжню поведінку Telegram поза цими правилами: доставку на пристрої, реальні ліміти, нові зміни API. Для цього — справжній токен і окремий тестовий бот.
    8. Щоб правило «хто адмін» було одне. Коли бот мав свій список, `/scrape` працював і без адмін-доступу API (де запис — `503`), а помилку в списку видно було лише як `ValueError`. Тепер адмін-доступ не налаштовано — адмінів немає ніде; `BOT_ADMIN_IDS` без нього або з не числовим id — `RuntimeError` при старті.
    9. Бот — окремий вхід, як Swagger чи Postman: йому потрібні ті самі ліміти, права й помилки, що й іншим клієнтам, тож він іде через API. Збирач — частина самого API, живе в його процесі й використовує ті самі функції (`validate_news`, `insert_new`, `NewsFanout`, `LIMITS["scrape"]`) напряму.

## Що далі { #next }

**Точка росту.** Бот пише сам, доки в Дмитра увімкнений ноутбук. Спробуй запустити все на іншому комп'ютері: потрібна та сама версія Python, ті самі бібліотеки, десяток змінних і міграції. Кожна дрібниця може бути іншою.

[Крок 10. Docker-образ](../10_docker/index.md) — `news_hub` в образі: API, бот і міграції запускаються однаково на будь-якій машині, а `BOT_TOKEN`, `TELEGRAM_WEBHOOK_SECRET` та інші секрети приходять змінними середовища, не з образу.

**Офіційна документація:** [aiogram](https://docs.aiogram.dev/en/latest/) — обробники й роутери; [Telegram Bot API](https://core.telegram.org/bots/api) — усі методи бота.
