---
title: "Телеграм бот для новин на Python: підписки і дайджест"
description: "Проєкт телеграм бота на Python: новини, підписка на слово, сповіщення, збір за розкладом, polling і webhook у FastAPI. Крок 9 агрегатора новин."
---

# Телеграм бот для новин на Python: підписки і дайджест

**Коротко.** Бот для новин сам пише людині, коли з'являється новина на її тему. Він не має власної бази: усі дані бере з API на FastAPI, як звичайний клієнт. Тому перевірки, ліміти й кеш лишаються в одному місці. Перевірити бота можна без токена, на локальній заміні Telegram.

> **Код кроку:** [`steps/09_telegram_bot`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/09_telegram_bot).
>
> **Передумови:** [Крок 8. Безпека: JWT, SSRF, webhook](../08_security/index.md) — запис лише адміну, секрети webhook порівнюються `compare_digest`.

!!! tip "Інтерактивна схема"
    [Telegram-бот: підписка на слово і сповіщення про нову новину](../../interactive/telegram_bot_flow.html){ target=_blank }

## Де ми зараз { #where }

Після кроку 8 агрегатор збирає новини з rbc.ua і RSS-джерел, зберігає їх у базі, аналізує моделлю (тема, тональність) і пускає до запису лише адміна з JWT. Зовнішній планувальник запускає збір підписаним webhook.

Це той крок, заради якого Дмитро все починав. Його мама, Олена, живе в іншому місті й читає новини вночі: оновлює канали, натрапляє на страшний заголовок без джерела і дзвонить синові о другій. Дмитро не може прибрати війну з маминого телефона. Але може прибрати шум: замість нічного оновлення — кілька слів, на які мама підписалась сама, і дайджест «головне за темами» в годину, яку вона обрала.

Мамі не байдужий, наприклад, бюджет. Щоб дізнатися, що нового, їй зараз треба відкрити `GET /api/news` у браузері чи Swagger — для неї це чужа мова. Новина про бюджет з'явилась у базі о 14:19, а Олена побачить її, лише коли Дмитро перешле посилання. Найчастіше — увечері, коли новина вже нікому не потрібна.

!!! warning "Бот — не система тривог"
    Про безпеку дбають офіційні застосунки повітряних тривог. Бот News Hub лише зменшує інформаційний шум: менше дублів, свої теми, дайджест у зручний час.

??? question "Подумай: в Олени є все, щоб читати новини, — публічний API. Чому їй цього замало?"
    Бо API **відповідає**, але сам **не говорить**. HTTP — це «запит → відповідь»: сервер мовчить, доки його не спитали. Щоб дізнатися про нову новину, Олена мусить питати знову і знову — і майже щоразу чути «нічого нового».

    Їй потрібен канал, у якому новини **приходять самі**, і бажано там, де вона й так проводить день: у месенджері.

## Проблема { #problem }

Потрібен вхід у News Hub, яким зручно користуватися з телефона і який сам пише, коли є щось цікаве. Telegram-бот підходить: мама й так щодня в Telegram. Олена натискає «📰 Новини» і бачить свіжі заголовки прямо в чаті, «🧭 Дайджест» — головне за темами, а `/subscribe бюджет` — і нова новина про бюджет прийде, щойно агрегатор її збере.

Але бот — це ще одна програма з доступом до наших даних. Тому вимоги до нього такі самі суворі, як до API:

- **у бота немає свого SQL і своєї логіки.** Він — **клієнт** того самого HTTP API, що й Swagger чи Postman. Тоді бот отримує ті самі перевірки, кеш, ліміти й помилки, а не їхню копію, яка колись розійдеться з оригіналом;
- **чужий текст не ламає бота.** Ім'я користувача чи заголовок новини з `<` або `&` не повинні робити бота німим;
- **ліміти Telegram і чужі рішення поважаємо.** Бот не стукає в чат, який його заблокував, і чекає, коли Telegram каже «зачекай»;
- **update від Telegram приймаємо так само обережно, як webhook кроку 8:** секрет, `compare_digest`, швидка відповідь;
- **усе тестується без мережі й без справжнього токена.**

І ще одна вимога, без якої підписки нічого не варті: новини мають з'являтися в базі **самі**, за розкладом, а не лише тоді, коли адмін натиснув «зібрати».

Що знадобиться з попередніх кроків: HTTP-запит і JSON ([Частина I](../../01_http_and_rest/README.md)); `async`/`await` ([Частина IV](../../04_async/README.md)); `Depends` і `lifespan` (крок 1); `BackgroundTasks` і rate limit на Redis (крок 4); тести з локальним aiohttp-сервером (крок 5); `analyze_news` (крок 7); JWT, секрет webhook і `compare_digest` (крок 8).

## Ідея: бот — ще одне віконце тієї самої кухні { #idea }

Уяви ресторан. Є зал з офіціантами (наш HTTP API), і от ресторан відкриває **віконце доставки** (бот). Через віконце замовляють інакше: кнопками в застосунку, а не в розмові з офіціантом. Але кухня одна. Віконце не варить свого борщу: воно передає замовлення на ту саму кухню і віддає те, що кухня приготувала.

Якби віконце мало свою маленьку кухню, борщ у залі й у доставці колись почав би відрізнятися: в одному місці додали сіль, в іншому забули. Тому правило просте: **віконце лише приймає замовлення і віддає страви, готує — кухня**.

У News Hub це означає:

- бот приймає повідомлення й натискання кнопок від Telegram;
- кожен екран бота — HTTP-запит до нашого API (`GET /api/events`, `POST /api/subscriptions/{chat_id}`…);
- відповідь API бот перетворює на текст HTML з кнопками.

??? question "Подумай: адмін змінив у API ліміт збору з 5 на 3 за хвилину. Що доведеться змінити в боті?"
    Нічого. Команда `/scrape` у боті — це `POST /api/scrape`, а ліміт перевіряє middleware API. Бот отримає `429` так само, як Postman, і покаже людині «⏳ Забагато запитів — спробуй через 60 с.». Тест `test_scrape_uses_the_same_rate_limit_as_api` це перевіряє ([розділ 1](bot_structure.md#admin)).

## Що додаємо { #what }

Цей крок великий: бот став повноцінним фронтендом News Hub. Ось що в ньому є і де про це читати.

**Сам бот** — чотири розділи:

1. [Бот над `news_hub`](bot_structure.md): `Bot`, `Dispatcher`, роутер, middleware, клієнт API (`bot/client.py`), кнопки й діалоги в кілька кроків. Двійник Telegram для тестів.
2. [Відповідь у HTML](html_replies.md): `esc`, `link`, `split_message` — чому бот мовчить на `<Олена>` і як цього не допустити.
3. [Телеграм бот розсилка: підписки, помилки 429 і 403](subscriptions_notify.md): таблиця `subscriptions`, ендпоінти з роллю `bot`, розсилка після збору; 403 і 429.
4. [Polling і webhook](polling_webhook.md): як update потрапляє до бота в розробці й на сервері.

**Новини самі:** [FastAPI: запуск задачі за розкладом без Celery](scheduled_collector.md) — цикл розкладу в `lifespan` і слот у Redis, щоб збір ішов раз на інтервал, скільки б процесів API не було.

**Що ще з'явилося в коді кроку**, але в цих розділах лише згадується: ранковий дайджест (`MorningDigest`), підписки на теми своїми словами (`topics.py`), «одна подія — одна картка» (`events.py`, `GET /api/events`), пошук без регістру кирилиці й у мережі (`search.py`, `websearch.py`), світові стрічки (`sites.py`), відповіді на питання й пояснення від моделі (`assist.py`, `POST /api/ask`, `POST /api/news/{id}/explain`), аналітика (`analytics.py`) і Mini App з WebSocket-оновленням (`webapp/index.html`, `webapp_auth.py`, `live.py`). Їхній код — у тій самій папці кроку, тести — у `tests/integration/test_search_world.py`, `test_events_top.py`, `test_topics_events.py`, `test_analytics.py`, `test_bot_api.py`.

### Барометр: що можна виміряти тоном новин { #barometer }

Коли в базі назбиралося кілька тижнів новин з темою й тональністю від моделі, Дмитро помічає: з тих самих рядків видно, як змінюється **тон** новин за темами. Він хоче більшого — «відчути стан суспільства»: чи стало сьогодні важче, ніж тиждень тому. Так з'являється «📊 Аналітика» (`analytics.py`, `GET /api/analytics?period=today` або `7d`): індекс настрою, тон за темою (`tone_by_topic`) і групою сайтів (`tone_by_group`), що піднімається в порядку денному, а що зникає.

Але межу треба назвати чесно. **Тон новин — не настрій людей.** Кожне джерело має свої акценти й само обирає, про що писати; модель, яка ставить тональність, помиляється (крок 7). Тож «барометр» міряє медіапростір — порядок денний зібраних сайтів, а не суспільство. Тому бот і підписує свій екран трендів: «Стан інформаційного поля за заголовками N джерел — це не соцопитування».

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 8: лише HTTP API"]
        direction LR
        C0["клієнт з JWT<br>Swagger, Postman"] --> A0["api.py<br>AdminDep, webhook HMAC"] --> R0["NewsRepository"] --> D0["база"]
    end
    subgraph NEW ["крок 9: бот — ще один клієнт API"]
        direction LR
        TG["Telegram Bot API"] -- "update" --> DP["Dispatcher<br>RateLimit → Router → Inject"]
        DP --> H["handlers<br>екрани й кнопки"]
        H -- "HTTP: UserApi<br>токен ролі bot" --> A["api.py<br>ті самі ендпоінти"]
        A --> R["репозиторії"] --> D["база"]
        S["цикл розкладу<br>Collector"] --> A2["збір<br>insert_new"]
        A2 -- "нові новини" --> N["Notifier"]
        H -- "sendMessage" --> TG
        N -- "sendMessage" --> TG
    end
    OLD --> NEW

    class C0,A0,R0 step
    class A,A2 warning
    class DP,H,N,S decision
    class R step
    class D0,D,TG success
```

- **Один застосунок — кілька входів.** Swagger, Postman, бот і Mini App ходять в один API. У папці `news_hub/bot/` немає жодного імпорту SQLAlchemy: `grep -rn "sqlalchemy" news_hub/bot` нічого не знаходить.
- **Бот вмикається змінною середовища.** Без `BOT_TOKEN` бота немає, і API працює як у кроці 8. Це перевіряє тест `test_without_bot_nothing_breaks`.
- **Сповіщення — наслідок збору.** Кожен шлях збору (`POST /api/scrape`, `/api/scrape/jobs`, підписаний webhook кроку 8, `/api/sources/{id}/fetch`, збирач за розкладом) передає щойно вставлені новини в `NewsFanout`, а той — підписникам.

## Файли кроку { #files }

Головні файли бота, розсилки й збирача:

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`news_hub/bot/factory.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/factory.py) | `create_bot` (з `TELEGRAM_API_URL`), `create_dispatcher`, FSM у Redis, профіль бота, ліміт 20 повідомлень за 60 с | новий |
| [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/client.py) | `NewsHubClient` і `UserApi`: бот як клієнт HTTP API, токени ролей `bot` і `admin` | новий |
| [`news_hub/bot/handlers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/handlers.py) | що робить бот на повідомлення й кнопки; стани FSM; помилки API; `build_router()` | новий |
| [`news_hub/bot/parsing.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/parsing.py) | `parse_input`: команда, кнопка меню і слово — одна дія | новий |
| [`news_hub/bot/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/views.py), [`keyboards.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/keyboards.py) | екрани (`Screen`) і кнопки (`CallbackData`) | нові |
| [`news_hub/bot/middlewares.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/middlewares.py) | `RateLimitMiddleware` (outer), `InjectMiddleware` (inner: `api` від імені людини) | новий |
| [`news_hub/bot/formatting.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/formatting.py) | `esc`, `link`, `split_message`, `MAX_MESSAGE = 4096`, `normalize_keyword`, `matches`, час «15 хв тому» | новий |
| [`news_hub/bot/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/settings.py), [`__main__.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/__main__.py) | `BOT_TOKEN`, `TELEGRAM_*`, `API_URL`, `WEBAPP_URL`; режим polling | нові |
| [`news_hub/notify.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/notify.py) | `build_messages`, `notify_subscribers` (403, 429), `Notifier`, `MorningDigest` | новий |
| [`news_hub/collector.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/collector.py) | `Collector`, `run_schedule`, `SCRAPE_INTERVAL_MINUTES` | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) | `start_bot` у `lifespan`, `NewsFanout` після збору, `POST /api/telegram/webhook`, ендпоінти з роллю `bot` | змінений |
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/security.py) | ролі `bot` і `user`, `TokenSigner`, `require_bot`, `BOT_ADMIN_IDS` → `AdminSettings.telegram_ids` | змінений |
| [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/repository.py), [`tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/tables.py) | `insert_new` → `list[NewNews]`, `SubscriptionRepository`, `ChatSettingsRepository`, `TopicRepository` | змінені |
| `migrations/versions/0004_…` – `0010_…` | підписки, налаштування чатів, теми, події, пошук, описи, аналітика | нові |
| [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/telegram_twin.py) | двійник Telegram Bot API на aiohttp: записує виклики, правила HTML, 401 / 403 / 429 / 409, кнопки | новий |
| `tests/unit/test_bot_formatting.py`, `test_bot_input.py` | 33 + 38 тестів: HTML, розріз, слова, налаштування, `parse_input`, час | нові |
| `tests/integration/test_bot.py`, `test_notify.py`, `test_telegram_webhook.py`, `test_bot_api.py` | 41 + 6 + 8 + 12 тестів: екрани й кнопки, розсилка, webhook, ролі, збирач | нові |
| `requirements.txt` | `aiogram>=3.32` | змінений |

## Порядок читання { #reading-order }

1. [Структура бота на aiogram 3: router і middleware](bot_structure.md) — з чого складається бот і як він дістає дані.
2. [Telegram бот HTML: екранування тексту і межа 4096](html_replies.md) — чому бот мовчить на `<Олена>` і як цього не допустити.
3. [Телеграм бот розсилка: підписки, помилки 429 і 403](subscriptions_notify.md) — хто що отримує після збору; 403 і 429.
4. [FastAPI: запуск задачі за розкладом без Celery](scheduled_collector.md) — новини з'являються самі, один збір на інтервал.
5. [Telegram webhook чи polling: aiogram у FastAPI](polling_webhook.md) — як update потрапляє до бота в розробці й на сервері.
6. [Контрольна точка](checkpoint.md) — тести, практика, самоперевірка.

Теорія до кроку — [Частина IX. Інтеграції: AI, LLM, Telegram](../../09_integrations/README.md) і [Залежності: `Depends` і `lifespan`](../../03_fastapi_core/dependencies.md).

## Запуск { #run }

З папки кроку `steps/09_telegram_bot`:

```bash
pip install -r requirements.txt
pytest -q                           # 600 passed, 2 deselected
mypy --strict news_hub              # Success: no issues found in 43 source files
alembic upgrade head                # … Running upgrade 0009 -> 0010, analytics_days — …
```

Без мережі й токена — бот проти двійника Telegram. Бот бере дані з API, тож потрібні чотири термінали: двійник, API, бот і «користувач»:

```bash
python -m tests.telegram_twin --port 8081                   # «Telegram» на 127.0.0.1:8081
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'         # з python -m news_hub.security (крок 8)
REDIS_URL=fakeredis:// fastapi dev                          # API на 127.0.0.1:8000 — бот бере дані звідси
REDIS_URL=fakeredis:// BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:8081 \
    BOT_ADMIN_IDS=1001 python -m news_hub.bot               # бот у режимі polling
curl -X POST localhost:8081/_twin/say -d '{"text": "/news", "chat_id": 1001}'   # «користувач» пише боту
curl 'localhost:8081/_twin/sent?chat_id=1001'                                   # що відповів бот
```

Зі справжнім ботом — токен від @BotFather (`/newbot`) у `BOT_TOKEN`, без `TELEGRAM_API_URL`. Токен — секрет: лише в змінних середовища, ніколи в коді чи git. Режим webhook на сервері — у розділі [Polling і webhook](polling_webhook.md#webhook-run).

Усі приклади з розділів кроку лежать у [`examples/telegram_bot/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/telegram_bot) і запускаються з папки кроку: `python ../../examples/telegram_bot/bot_demo.py`.

## Порівняння з кроком 8 { #diff }

```bash
git diff --no-index --stat steps/08_security steps/09_telegram_bot
git diff --no-index steps/08_security/news_hub steps/09_telegram_bot/news_hub
```

`--no-index` порівнює папки на диску, а не в git, тож якщо ти вже запускав тести чи mypy, у `--stat` потраплять і файли `__pycache__/*.pyc` та `.mypy_cache` — їх можна пропустити. Без них: 79 файлів, `+11422 −145`. Найбільші зміни в коді застосунку — `api.py` (+1126), `webapp/index.html` (977 рядків), `bot/handlers.py` (694), `bot/views.py` (413), `analytics.py` (405), `bot/client.py` (398), `assist.py` (346), `collector.py` (309). Тестів стало 600 замість 322.

## Що далі { #next }

Почни з розділу [Структура бота на aiogram 3](bot_structure.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 10. Docker-образ](../10_docker/index.md): тепер у застосунку є API, база, Redis, бот і збирач, і все це запускається кількома командами з десятком змінних середовища. Крок 10 пакує `news_hub` в образ, а `BOT_TOKEN` і секрети лишаються змінними середовища — не в образі.

**Офіційна документація:** [aiogram](https://docs.aiogram.dev/en/latest/) — обробники й роутери; [Telegram Bot API](https://core.telegram.org/bots/api) — усі методи бота.
