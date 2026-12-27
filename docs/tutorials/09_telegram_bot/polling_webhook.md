---
title: "Telegram webhook чи polling: aiogram у FastAPI"
description: "Чим polling відрізняється від webhook у телеграм боті і як запустити обидва: окремий процес удома, webhook aiogram у FastAPI, секретний заголовок і HTTPS."
---

# Telegram webhook чи polling: aiogram у FastAPI

**Коротко.** Polling – бот сам питає Telegram про нові повідомлення, публічна адреса не потрібна, тож він зручний удома. Webhook – Telegram надсилає повідомлення на твою адресу з `https`, і бот живе всередині FastAPI. Для webhook задай секрет і перевіряй заголовок, бо адресу може викликати будь-хто.

> Крок 9 · розділ 5 з 5. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/api.py) (`start_bot`, `POST /api/telegram/webhook`), [`news_hub/bot/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/settings.py), [`news_hub/bot/__main__.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/news_hub/bot/__main__.py), [`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/09_telegram_bot/tests/integration/test_telegram_webhook.py).
> Приклад: [`examples/telegram_bot/settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py).
> Теорія: [Частина IX. Інтеграції](../../09_integrations/README.md), [Частина VIII. Безпека API](../../08_security/README.md).

> **Що ти винесеш з цього розділу.** Ти дізнаєшся два способи, якими Telegram доставляє повідомлення боту, і коли який обрати. Ти запустиш бота окремим процесом на своїй машині, а потім — усередині FastAPI на сервері, і побачиш, як захистити публічну адресу, на яку може постукати будь-хто. Усе — наживо, проти двійника Telegram, зі справжнім журналом.

## Задача { #task }

Довести update від Telegram до `Dispatcher` з [розділу 1](bot_structure.md). На машині розробника публічної адреси немає, на сервері вона є. Тому потрібні два режими, і обидва — з тим самим ботом:

- **розробка:** запуск однією командою, без https;
- **сервер:** бот — частина застосунку FastAPI, update приходить HTTP-запитом, і цей запит захищений так само, як webhook кроку 8.

## Ідея: пошта до запитання і кур'єр { #idea }

Уяви, що ти чекаєш листів. Є два способи їх отримувати.

**Пошта до запитання.** Ти сам ходиш на пошту й питаєш: «Є щось для мене?» Якщо немає — чекаєш і питаєш знову. Тобі не потрібна адреса: досить знати, де пошта. Але ходити треба постійно.

**Кур'єр.** Ти даєш пошті свою адресу, і кур'єр приносить кожен лист сам, щойно він прийшов. Ходити нікуди не треба, але потрібна адреса, яку кур'єр може знайти, і двері, які не відчинять будь-кому, хто назветься кур'єром.

І одне правило пошти: **або до запитання, або кур'єр.** Якщо ти дав адресу, листи до запитання вже не лежать.

| Пошта | Telegram |
|---|---|
| до запитання: «є щось?» | **polling**: бот викликає `getUpdates` |
| кур'єр на твою адресу | **webhook**: Telegram робить `POST` на нашу URL-адресу |
| адреса, яку можна знайти | публічна адреса з `https://` |
| пароль кур'єра на дверях | секретний заголовок `X-Telegram-Bot-Api-Secret-Token` |
| «або — або» | поки webhook увімкнено, `getUpdates` → `409 Conflict` |

## Два способи доставки { #modes }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"є публічна адреса<br>з https?"} -- ні --> P["polling:<br>python -m news_hub.bot"]
    Q1 -- так --> Q2{"бот — частина<br>вебзастосунку?"}
    Q2 -- так --> W["webhook у FastAPI:<br>POST /api/telegram/webhook"]
    Q2 -- ні --> P2["polling або окремий<br>webhook-сервіс"]
    P --> N1["бот питає getUpdates;<br>по дані — HTTP на API_URL"]
    W --> N2["Telegram сам надсилає update;<br>бот ходить в API без мережі"]

    class Q1,Q2 decision
    class P,P2,W success
    class N1,N2 warning
```

??? question "Подумай: polling простіший і не потребує https. Навіщо тоді взагалі webhook?"
    Polling — це постійні запитання. Бот питає Telegram «є нові?» знову й знову, і майже щоразу чує «ні». На одному сервері це дрібниця. Але процес polling має працювати **завжди** і окремо від API, а отже — це ще один сервіс, який треба запускати, перезапускати й моніторити.

    Webhook вбудовується в застосунок, який і так працює на сервері з https: окремого процесу немає, update приходить миттєво, і бот ходить в API без мережі (`ASGITransport`). Ціна — публічна адреса, на яку може постукати будь-хто. Тому її треба захистити.

Ще одна різниця, специфічна для News Hub: **де живе бот і як він дістає дані**.

- **Polling** — окремий процес `python -m news_hub.bot`. Бази він не відкриває; по дані ходить HTTP-запитами на `API_URL` (за замовчуванням `http://127.0.0.1:8000`).
- **Webhook** — бот у процесі API. Той самий `NewsHubClient` ходить у той самий застосунок через `httpx.ASGITransport(app)` ([розділ 1](bot_structure.md#client)).

А розсилка, збирач за розкладом і ранковий дайджест **завжди** живуть в API — у будь-якому режимі. Тому `BOT_TOKEN` потрібен і процесу API, навіть якщо бот працює через polling.

## Зміна 1: налаштування зі змінних середовища { #settings }

```python title="news_hub/bot/settings.py"
# Telegram приймає secret_token лише з цих символів, 1–256 (https://core.telegram.org/bots/api#setwebhook)
SECRET_TOKEN = re.compile(r"^[A-Za-z0-9_-]{32,256}$")


@dataclass(frozen=True)
class BotSettings:
    token: str
    api_url: str | None = None            # двійник або локальний Bot API server; None — api.telegram.org
    webhook_url: str | None = None        # задано — webhook; ні — polling (python -m news_hub.bot)
    webhook_secret: str | None = None
    news_api_url: str = DEFAULT_API_URL   # API_URL: куди бот у режимі polling ходить по дані (наш FastAPI)
    webapp_url: str | None = None         # WEBAPP_URL: адреса Mini App (лише https://)
    # Хто адмін у боті (BOT_ADMIN_IDS) — не тут, а в AdminSettings (security.py): одне правило для API і бота


def load_bot_settings(env: Mapping[str, str] = os.environ) -> BotSettings | None:
    token = env.get("BOT_TOKEN", "")
    if not token:
        return None
    webhook_url = env.get("TELEGRAM_WEBHOOK_URL") or None
    secret = env.get("TELEGRAM_WEBHOOK_SECRET") or None
    if webhook_url:
        if not webhook_url.startswith("https://") and not env.get("TELEGRAM_API_URL"):
            raise RuntimeError("TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://")
        if secret is None or not SECRET_TOKEN.fullmatch(secret):
            raise RuntimeError("TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - "
                               "(згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')")
    return BotSettings(token=token, api_url=env.get("TELEGRAM_API_URL") or None, webhook_url=webhook_url,
                       webhook_secret=secret, news_api_url=env.get("API_URL") or DEFAULT_API_URL,
                       webapp_url=load_webapp_url(env))
```

Прочитаймо по рядках:

- **немає `BOT_TOKEN` → `None`.** Бота немає, API працює як у кроці 8;
- **є `TELEGRAM_WEBHOOK_URL` → режим webhook.** Тоді адреса має бути `https://` (виняток — коли `TELEGRAM_API_URL` веде на двійника) і потрібен секрет;
- **`API_URL`** — куди polling-бот ходить по дані;
- **`WEBAPP_URL`** — адреса Mini App, лише `https://`.

Вивід [`settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/telegram_bot/settings_demo.py) (у квадратних дужках — які змінні задано):

```text
--- load_bot_settings
[]
    None
['BOT_TOKEN']
    BotSettings(token='1:x', api_url=None, webhook_url=None, webhook_secret=None, news_api_url='http://127.0.0.1:8000', webapp_url=None)
['API_URL', 'BOT_TOKEN', 'WEBAPP_URL']
    BotSettings(token='1:x', api_url=None, webhook_url=None, webhook_secret=None, news_api_url='http://api:8000', webapp_url='https://news.example/app')
['BOT_TOKEN', 'WEBAPP_URL']
    RuntimeError: WEBAPP_URL: Telegram відкриває Mini App лише за https:// (наприклад https://news.example/app)
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_URL: Telegram надсилає webhook лише на https://
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - (згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')
['BOT_TOKEN', 'TELEGRAM_WEBHOOK_SECRET', 'TELEGRAM_WEBHOOK_URL']
    RuntimeError: TELEGRAM_WEBHOOK_SECRET: 32–256 символів A-Z a-z 0-9 _ - (згенеруй: python -c 'import secrets; print(secrets.token_urlsafe(48))')
```

Останні два випадки — без секрету взагалі і з секретом `short`: та сама помилка. `secrets.token_urlsafe(48)` дає 64 символи з потрібного набору.

??? question "Подумай: Telegram сам дозволяє `secret_token` довжиною від 1 символу. Навіщо `news_hub` вимагає щонайменше 32?"
    Секрет з одного-двох символів підбирається перебором за хвилини: це лише кілька тисяч варіантів. А webhook — публічна адреса без JWT; секрет — єдине, що відрізняє Telegram від будь-кого. Тому правило те саме, що для `JWT_SECRET` у кроці 8: довгий і випадковий.

    І перевірка — **на старті**, а не на першому update: краще застосунок, що не стартує з поясненням, ніж бот, що мовчить.

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `BOT_TOKEN` | — | токен бота від @BotFather; без нього бота немає, API працює як у кроці 8 |
| `TELEGRAM_WEBHOOK_URL` | — | задано — режим webhook; лише `https://`, крім випадку з `TELEGRAM_API_URL` |
| `TELEGRAM_WEBHOOK_SECRET` | — | обов'язковий з webhook: 32–256 символів `A-Z a-z 0-9 _ -` |
| `TELEGRAM_API_URL` | api.telegram.org | інший сервер Bot API: двійник або локальний Bot API server |
| `API_URL` | `http://127.0.0.1:8000` | куди polling-бот ходить по дані |
| `WEBAPP_URL` | — | адреса Mini App (лише `https://`); тоді кнопка меню відкриває її |
| `BOT_ADMIN_IDS` | — | `user_id` через кому: кому дозволено `/scrape` і «🛠 Адмін»; читає `load_admin_settings` (нижче) |

### Хто адмін у боті — там само, де адмін API { #bot-admins }

**Було.** Перша версія кроку читала `BOT_ADMIN_IDS` у `load_bot_settings` і клала в `BotSettings.admin_ids`. Вийшло два незалежні правила «хто адмін»: адмін API — з `AdminSettings` (крок 8), адмін бота — зі свого списку. Бот з `BOT_ADMIN_IDS=1001` давав `/scrape`, навіть коли адмін-доступ API не налаштовано зовсім (запис в API — `503`). А `BOT_ADMIN_IDS=1001,@olena` падав на старті з голим `ValueError: invalid literal for int() with base 10: '@olena'`.

**Стало.** `BOT_ADMIN_IDS` — поле тих самих `AdminSettings`, що й ім'я та хеш пароля:

```python title="news_hub/security.py (фрагмент)"
@dataclass(frozen=True)
class AdminSettings:
    jwt_secret: str
    username: str
    password_hash: str
    expire_minutes: int = 30
    telegram_ids: frozenset[int] = frozenset()     # адміни в боті: /scrape (крок 9)


def parse_telegram_ids(raw: str) -> frozenset[int]:
    """BOT_ADMIN_IDS=1001, 2002 → {1001, 2002}. Не число — помилка при старті, а не «адміна немає»."""
    items = [item for item in raw.replace(" ", "").split(",") if item]
    if not all(item.isascii() and item.isdecimal() for item in items):
        raise RuntimeError("BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002")
    return frozenset(int(item) for item in items)


def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    telegram_ids = parse_telegram_ids(env.get("BOT_ADMIN_IDS", ""))
    if not secret and not password_hash:
        if telegram_ids:
            # Раніше бот мав власний список адмінів і працював без адмінки API: два правила «хто адмін».
            raise RuntimeError("BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                               "(адмін один для API і бота)")
        return None
    ...                                            # перевірки секрету й хешу — як у кроці 8
    return AdminSettings(..., telegram_ids=telegram_ids)


def telegram_admin_ids(settings: AdminSettings | None) -> frozenset[int]:
    """Кому в боті можна /scrape: адмінку не налаштовано — нікому."""
    return settings.telegram_ids if settings is not None else frozenset()
```

Перевірка (`settings_demo.py`): адміни з налаштованим доступом, без `BOT_ADMIN_IDS`, без адмінки взагалі; потім три помилки — `BOT_ADMIN_IDS` без адмінки, `1001,@olena` і повноширинні цифри `１００１`:

```text
--- хто адмін у боті: AdminSettings.telegram_ids
frozenset({1001, 2002})
frozenset()
frozenset()
RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
```

`１００１` — «повноширинні» цифри: `isdecimal()` для них `True`, тому потрібен ще `isascii()` (та сама пастка, що з `²` у часі webhook, [крок 8](../08_security/webhooks.md#change)). Тести — `test_bot_admins_are_part_of_admin_settings` і `test_bad_bot_admins_fail_at_start` (3 випадки) у `tests/unit/test_security.py`. Правило те саме, що для секретів у кроці 8: погано налаштовано — застосунок не стартує; адмін-доступ не налаштовано — адміна немає **ніде**, ні в API, ні в боті.

??? question "Подумай: у кроці 9 адмінка потрібна боту не лише для `/scrape`. Навіщо polling-боту `JWT_SECRET`, навіть якщо адмінів у ньому немає?"
    Щоб підписувати запити до API. Підписки чату — ендпоінти з роллю `bot` ([розділ 3](subscriptions_notify.md#subscriptions)), і токен цієї ролі бот підписує сам ключем `JWT_SECRET` (`TokenSigner`). Без ключа бот не зміг би навіть показати Олені її підписки.

    Тому `python -m news_hub.bot` без адмінки взагалі не стартує, з поясненням ([зміна 2](#polling)).

## Зміна 2: polling для розробки { #polling }

```python title="news_hub/bot/__main__.py (фрагмент)"
async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = load_bot_settings()
    if settings is None:
        raise SystemExit("Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL")
    admin = load_admin_settings()
    if admin is None:
        raise SystemExit("Бот підписує запити до API ключем JWT_SECRET: задай JWT_SECRET і ADMIN_PASSWORD_HASH "
                         "(ті самі, що й для API)")
    redis = make_redis()
    client = NewsHubClient(settings.news_api_url, TokenSigner(admin))
    bot = create_bot(settings.token, settings.api_url)
    dp = create_dispatcher(client, redis, telegram_admin_ids(admin), settings.webapp_url)
    try:
        await bot.delete_webhook()
        await setup_bot_profile(bot, settings.webapp_url)
        await dp.start_polling(bot, allowed_updates=allowed_updates(dp))
    finally:
        await bot.session.close()
        await client.aclose()
        await redis.aclose()
```

По кроках:

1. **налаштування бота й адмінки** — без них зупинка з поясненням (`SystemExit`);
2. **клієнт API** — справжній HTTP на `API_URL` з `TokenSigner` (у webhook — `ASGITransport`);
3. **`delete_webhook()` — першим.** Telegram не віддає update обома способами одночасно: поки на боті висить webhook (наприклад, від сервера), `getUpdates` отримує `409`;
4. **`setup_bot_profile`** — меню команд, опис, кнопка меню;
5. **`start_polling(..., allowed_updates=allowed_updates(dp))`** — які види update просити. `allowed_updates(dp)` питає сам диспетчер, на що в нього є handlers: `message` і `callback_query`;
6. **`finally`** — закрити все, що відкрили, навіть після Ctrl+C.

??? question "Подумай: навіщо `allowed_updates`? Хіба Telegram і так не надсилає все?"
    Telegram **запам'ятовує** останній список `allowed_updates`. Якщо колись бот попросив лише `["message"]`, а потім з'явилися inline-кнопки, натискання (`callback_query`) просто не приходитимуть — і кнопки «мовчатимуть» без жодної помилки.

    Тому список не пишемо руками, а беремо з диспетчера: додав handler кнопок — `callback_query` з'явився в списку сам. Тест `test_profile_and_allowed_updates` перевіряє, що там є і `message`, і `callback_query`.

### Наживо: API, бот і двійник { #polling-run }

Чотири термінали з папки кроку. База — файл SQLite після `alembic upgrade head`, Redis — `fakeredis://`. `JWT_SECRET` і `ADMIN_PASSWORD_HASH` — з `python -m news_hub.security` ([крок 8](../08_security/admin_jwt.md#bcrypt)), однакові для API і бота:

```bash
python -m tests.telegram_twin --port 18081
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…' REDIS_URL=fakeredis://
uvicorn news_hub.api:app --port 18047
API_URL=http://127.0.0.1:18047 BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:18081 \
    BOT_ADMIN_IDS=1001 python -m news_hub.bot
```

У четвертому терміналі — «користувач» 1001 (він же адмін):

```bash
curl -X POST localhost:18081/_twin/say -d '{"text": "/news", "chat_id": 1001}'
curl -X POST localhost:18081/_twin/say -d '{"text": "/scrape snapshot", "chat_id": 1001}'
curl -X POST localhost:18081/_twin/say -d '{"text": "/news 2", "chat_id": 1001}'
curl 'localhost:18081/_twin/sent?chat_id=1001'
```

Кожен `/_twin/say` відповідає `{"mode": "polling", "queued": 1}` — update чекає в черзі, поки бот його не забере. `/_twin/sent` повертає JSON-список; тут — по рядку на повідомлення:

```text
'📰 <b>Свіжі новини</b>\n\nНовин поки немає — зазирни трохи згодом.'
'Зібрано: 168, нових: 168, відхилено: 0'
'📰 <b>Свіжі новини</b> · 1–2\n\n<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>\n<i>rbc.ua · щойно</i>\n\n<b>2.</b> <b><a href="https://www.rbc.ua/rus/news/bilshe-9-travnya-k-ukrayina-zminila-format-1778170522.html">Більше не "9 травня": як Україна змінила формат вшанування перемоги над нацизмом</a></b>\n<i>rbc.ua · щойно</i>'
```

Найцікавіше — у журналі **бота**: кожен update — HTTP-запити до нашого API:

```text
2026-12-16 11:39:33,806 INFO aiogram.dispatcher: Start polling
2026-12-16 11:39:33,807 INFO aiogram.dispatcher: Run polling for bot @news_hub_bot id=123456 - 'news_hub'
2026-12-16 11:39:34,867 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/events?skip=0&limit=6&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:39:34,879 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:39:34,883 INFO aiogram.event: Update id=1 is handled. Duration 67 ms by bot id=123456
2026-12-16 11:39:36,886 INFO httpx: HTTP Request: POST http://127.0.0.1:18047/api/scrape "HTTP/1.1 200 OK"
2026-12-16 11:39:36,887 INFO aiogram.event: Update id=3 is handled. Duration 57 ms by bot id=123456
2026-12-16 11:39:38,856 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/events?skip=0&limit=3&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:39:38,863 INFO httpx: HTTP Request: GET http://127.0.0.1:18047/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:39:38,865 INFO aiogram.event: Update id=5 is handled. Duration 20 ms by bot id=123456
```

А в журналі **API** — ті самі запити з його боку:

```text
11:39:34 INFO news_hub: 9616b662 GET /api/events → 200 22.2 ms
11:39:34 INFO news_hub: 890e6e59 GET /api/news/stats → 200 9.8 ms
11:39:36 INFO news_hub: 3d4cb47b POST /api/scrape → 200 52.8 ms
11:39:38 INFO news_hub: 999b9d97 GET /api/events → 200 8.8 ms
11:39:38 INFO news_hub: cd3447c5 GET /api/news/stats → 200 5.4 ms
```

??? question "Подумай: `/news 2` просить дві новини, а бот запитує в API `limit=3`. `/news` (5 новин) — `limit=6`. Звідки «зайва» новина?"
    Щоб знати, чи показувати кнопку «Старіші ➡️». Якщо API повернув на одну новину більше, ніж треба показати, — далі ще щось є. Це дешевше, ніж окремий запит «скільки всього новин». `news_page` у `views.py` показує `size` новин, а «зайва» лише вмикає кнопку.

Без налаштувань бот не стартує, і кожна відмова пояснює, що робити:

```text
Задай BOT_TOKEN (від @BotFather); для двійника — ще TELEGRAM_API_URL
Бот підписує запити до API ключем JWT_SECRET: задай JWT_SECRET і ADMIN_PASSWORD_HASH (ті самі, що й для API)
RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
```

## Зміна 3: webhook у FastAPI { #webhook }

З `BOT_TOKEN` застосунок збирає бота в `lifespan`, а з `TELEGRAM_WEBHOOK_URL` — ще й реєструє webhook:

```python title="news_hub/api.py (фрагмент)"
async def start_bot(app: FastAPI) -> None:
    """Крок 9: бот у процесі API. Сповіщення, збирач і ранковий дайджест — тут у будь-якому режимі.

    У режимі webhook тут же й обробка update: бот ходить у цей самий застосунок через `httpx.ASGITransport(app)` —
    той самий клієнт API, що й у polling, з усіма middleware, але без мережі й без запиту «самому собі».
    """
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_client = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    signer = TokenSigner(app.state.admin) if app.state.admin is not None else None
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    app.state.dispatcher = dp = create_dispatcher(client, app.state.redis, telegram_admin_ids(app.state.admin),
                                                  settings.webapp_url)
    if settings.webhook_url:
        await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                              allowed_updates=allowed_updates(dp))
    await setup_bot_profile(bot, settings.webapp_url)
```

А при зупинці (`lifespan` після `yield`):

```python title="news_hub/api.py (фрагмент lifespan)"
    if app.state.bot_client is not None:
        await app.state.bot_client.aclose()
    if app.state.bot is not None:
        await app.state.bot.session.close()   # webhook НЕ видаляємо: під час перезапуску його вже міг
```

??? question "Подумай: бот, клієнт і диспетчер лежать в `app.state`. Чому не `Depends(..., scope="lifespan")`, як сховище в кроці 1?"
    Бо ними користуються не лише ендпоінти. Диспетчер обробляє update **у фоновій задачі** після відповіді webhook, `Notifier` надсилає повідомлення з фонової задачі після збору, а збирач — з циклу розкладу, який запускає сам `lifespan`. Жодне з цих місць не є ендпоінтом, тож `Depends` туди не дотягується. Об'єкти, спільні для запитів і для коду поза запитами, створюються один раз у `lifespan` і живуть в `app.state` ([Задача за розкладом](scheduled_collector.md#app-state)).

Сам ендпоінт:

```python title="news_hub/api.py (фрагмент)"
TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


@app.post("/api/telegram/webhook", tags=["telegram"], summary="Update від Telegram", description=TELEGRAM_WEBHOOK_DOC,
          responses={400: error_doc("Тіло запиту — не update Telegram.", "це не update Telegram"),
                     401: error_doc("Секретний заголовок `X-Telegram-Bot-Api-Secret-Token` не збігається.",
                                    "неправильний секрет webhook"),
                     413: BODY_TOO_LARGE,
                     503: error_doc("Бот вимкнений або працює в режимі polling.",
                                    "бот вимкнений або працює через polling")})
async def telegram_webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    bot, dispatcher, settings = request.app.state.bot, request.app.state.dispatcher, request.app.state.telegram
    if bot is None or dispatcher is None or settings is None or settings.webhook_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="бот вимкнений або працює через polling")
    if not verify_secret_token(settings.webhook_secret.encode(), request.headers.get(TELEGRAM_SECRET_HEADER)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильний секрет webhook")
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except (ValueError, ValidationError) as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="це не update Telegram") from error
    background.add_task(dispatcher.feed_update, bot, update)
    return {"ok": True}
```

```python title="news_hub/webhooks.py (фрагмент)"
def verify_secret_token(expected: bytes, received: str | None) -> bool:
    """Для Telegram (крок 9): заголовок X-Telegram-Bot-Api-Secret-Token, порівняння без витоку часу."""
    return received is not None and hmac.compare_digest(received.encode(), expected)
```

Шлях одного запиту, покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. бот увімкнений у режимі webhook?"]
        direction LR
        a1{"bot, dispatcher<br>і webhook_secret є?"} -- ні --> a2["503 бот вимкнений<br>або працює через polling"]
    end
    subgraph S2 ["2. секретний заголовок"]
        direction LR
        b1{"verify_secret_token<br>compare_digest"} -- ні --> b2["401 неправильний<br>секрет webhook"]
    end
    subgraph S3 ["3. тіло — це update?"]
        direction LR
        c1{"Update.model_validate"} -- ні --> c2["400 це не<br>update Telegram"]
    end
    subgraph S4 ["4. відповідь і обробка"]
        direction LR
        d1["200 ok: true"] --> d2["після відповіді:<br>dispatcher.feed_update"]
    end
    S1 -- так --> S2
    S2 -- так --> S3
    S3 -- так --> S4

    class a1,b1,c1 decision
    class a2,b2,c2 error
    class d1 success
    class d2 warning
```

??? question "Подумай: чому спершу секрет, а потім розбір тіла? Хіба не все одно, в якому порядку відмовляти?"
    Не все одно. Розбір чужого JSON — це робота, яку може замовити будь-хто: великий чи хитро вкладений документ змушує сервер витрачати процесор і пам'ять. Секрет перевіряється за мікросекунди і не залежить від тіла. Тому чуже тіло ми **не розбираємо взагалі** — точно як webhook кроку 8, де підпис HMAC перевіряється до `json.loads`.

??? question "Подумай: чому `200` одразу, а обробка — у `BackgroundTasks`? Бот же все одно відповість людині."
    Telegram чекає відповіді на webhook недовго. Не дочекавшись, він вважає доставку невдалою і **надсилає той самий update повторно**. Якщо обробка `/news` триває довше (запит до API, модель), бот відповів би людині двічі. Швидке `200` каже Telegram «отримав», а вся робота йде після.

    Наслідок: порядок відповідей не гарантований. Два швидкі update можуть оброблятися паралельно.

Ще кілька рішень цього ендпоінта:

- **секрет у заголовку, а шлях без секрету** — шлях потрапляє в журнали доступу (uvicorn, nginx);
- **`compare_digest`, а не `==`** — `==` зупиняється на першому неспівпадінні, і за часом відповіді секрет можна підбирати по символу;
- **без `AdminDep`** — у Telegram немає нашого JWT; захист — секретний заголовок. Тому шлях додано в `PUBLIC` тесту `test_admin_api.py` з поясненням;
- **webhook не видаляється при зупинці** — під час перезапуску новий процес уже поставив webhook; старий, прибираючи його, лишив би бота без update.

Тест кроку 8 `test_every_other_endpoint_requires_admin` спрацював, як і мав: новий `POST` без `AdminDep` зробив його червоним, доки шлях не додали в `PUBLIC` — свідомо, з коментарем:

```python title="tests/integration/test_admin_api.py (фрагмент)"
    ("POST", "/api/telegram/webhook"),              # крок 9: свій захист — секретний заголовок Telegram
```

### Час у запиті { #sequence }

```mermaid
sequenceDiagram
    participant U as користувач у Telegram
    participant T as Telegram Bot API
    participant A as news_hub (FastAPI)
    participant D as Dispatcher (aiogram)
    participant C as NewsHubClient

    Note over A,T: старт: setWebhook(url, secret_token, allowed_updates)
    U->>T: /news 1
    T->>A: POST /api/telegram/webhook<br/>X-Telegram-Bot-Api-Secret-Token
    A->>A: verify_secret_token → Update.model_validate
    A-->>T: 200 {"ok": true}
    A->>D: feed_update (після відповіді)
    D->>C: api.news(0, 1)
    C->>A: GET /api/events (ASGITransport, без мережі)
    A-->>C: 200 [...]
    D->>T: sendMessage(chat_id, HTML)
    T-->>U: 📰 Свіжі новини · 1–1
```

## Результат: webhook наживо { #webhook-run }

uvicorn з ботом, «Telegram» — двійник. `TELEGRAM_WEBHOOK_URL` на `http://` дозволено лише тому, що задано `TELEGRAM_API_URL`:

```bash
python -m tests.telegram_twin --port 18081
export REDIS_URL=fakeredis:// BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:18081
export TELEGRAM_WEBHOOK_URL=http://127.0.0.1:18047/api/telegram/webhook
export TELEGRAM_WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn news_hub.api:app --port 18047
```

Webhook зареєстрував `lifespan`, і `/_twin/say` тепер не ставить update у чергу, а надсилає його на нашу адресу:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo
{"ok": true, "result": {"url": "http://127.0.0.1:18047/api/telegram/webhook", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/news 1", "chat_id": 2002}'
{"mode": "webhook", "status": 200}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/start", "chat_id": 2002, "first_name": "<Олена & Ко>"}'
{"mode": "webhook", "status": 200}
```

Що отримав чат 2002 (перші 160 символів кожного повідомлення):

```text
"Привіт, <b>&lt;Олена &amp; Ко&gt;</b>! 👋\nЯ — бот новинного агрегатора news_hub: збираю свіжі новини з українських сайтів, показую головне й пишу сам, коли з'явл"
'📰 <b>Свіжі новини</b> · 1–1\n\n<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки кошт'
```

Журнал uvicorn:

```text
11:39:59 INFO news_hub: 09da533a POST /api/telegram/webhook → 200 7.3 ms
11:39:59 INFO news_hub: 0633c754 POST /api/telegram/webhook → 200 1.0 ms
11:39:59 INFO news_hub: fe6b63d4 GET /api/events → 200 15.1 ms
11:39:59 INFO news_hub: bb92088b GET /api/news/stats → 200 8.4 ms
```

Що тут видно:

- **`200` за кілька мілісекунд** — обробка йде вже після відповіді.
- **`GET /api/events` і `GET /api/news/stats` — після обох `200`.** Це бот у фоновій задачі ходить в API через `ASGITransport`: запит проходить middleware журналу, як будь-який інший, але без мережі. Рядків uvicorn `INFO: 127.0.0.1… "GET …"` для них немає: uvicorn їх не бачив.
- **Привітання прийшло першим**, хоча `/start` надіслано другим: `/start` не ходить в API, а `/news 1` — ходить. Порядок відповідей не гарантований.

Чужі запити — повз двійника, напряму:

```text
$ curl -s -w ' %{http_code}\n' -X POST localhost:18047/api/telegram/webhook -H 'Content-Type: application/json' -d '{"update_id": 1}'
{"detail":"неправильний секрет webhook"} 401
$ curl -s -w ' %{http_code}\n' -X POST localhost:18047/api/telegram/webhook -H "X-Telegram-Bot-Api-Secret-Token: $TELEGRAM_WEBHOOK_SECRET" -H 'Content-Type: application/json' -d '{"hello": "world"}'
{"detail":"це не update Telegram"} 400
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getUpdates
{"ok": false, "error_code": 409, "description": "Conflict: can't use getUpdates method while webhook is active"}
```

```text
11:40:01 INFO news_hub: 34382c40 POST /api/telegram/webhook → 401 0.4 ms
11:40:01 INFO news_hub: fa9740f9 POST /api/telegram/webhook → 400 0.5 ms
```

Зупиняємо uvicorn — webhook лишається:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo
{"ok": true, "result": {"url": "http://127.0.0.1:18047/api/telegram/webhook", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/help", "chat_id": 2002}'
{"mode": "webhook", "error": "ClientConnectorError: Cannot connect to host 127.0.0.1:18047 ssl:default [Connect call failed ('127.0.0.1', 18047)]"}
```

Новий процес, що стартує на місці старого, отримає наступні update. Перемкнутися на polling — `python -m news_hub.bot`: він сам викличе `deleteWebhook`. API при цьому вимкнений, і бот чесно про це каже:

```text
$ curl -s localhost:18081/bot123456:TEST-TOKEN/getWebhookInfo      # після старту python -m news_hub.bot
{"ok": true, "result": {"url": "", "has_custom_certificate": false, "pending_update_count": 0}}
$ curl -s -X POST localhost:18081/_twin/say -d '{"text": "/news 1", "chat_id": 3003}'
{"mode": "polling", "queued": 1}
```

```text
2026-12-16 11:40:07,923 INFO news_hub: API відповів 0: API недоступний: ConnectError
2026-12-16 11:40:07,926 INFO aiogram.event: Update id=6 is handled. Duration 16 ms by bot id=123456
```

Чат 3003 отримав `'😕 Сервер новин зараз недоступний. Спробуй трохи пізніше.'` — handler помилок з [розділу 1](bot_structure.md#errors).

На сервері — те саме без `TELEGRAM_API_URL` і з `TELEGRAM_WEBHOOK_URL=https://<твій домен>/api/telegram/webhook`: Telegram надсилає webhook лише на `https://`.

## Тести { #tests }

```python title="tests/integration/test_telegram_webhook.py (фрагмент)"
@pytest.mark.parametrize("headers", [{}, {"X-Telegram-Bot-Api-Secret-Token": "guess"},
                                     {"X-Telegram-Bot-Api-Secret-Token": WEBHOOK_SECRET[:-1]}])
async def test_wrong_secret_is_401(bot_api: httpx.AsyncClient, twin: TelegramTwin, headers: dict[str, str]) -> None:
    """JWT адміна в клієнті webhook не допомагає: Telegram не має токена — лише секретний заголовок."""
    response = await bot_api.post(URL, json=twin.make_update("/scrape snapshot"), headers=headers)
    assert response.status_code == 401
    assert twin.sent() == []                                             # update не дійшов до бота


async def test_lifespan_sets_webhook_and_keeps_it(twin: TelegramTwin, monkeypatch: pytest.MonkeyPatch) -> None:
    """З BOT_TOKEN + TELEGRAM_WEBHOOK_URL застосунок сам реєструє webhook із секретом — і не видаляє його при
    зупинці: під час перезапуску новий процес уже поставив свій webhook."""
    monkeypatch.setenv("BOT_TOKEN", twin.token)
    monkeypatch.setenv("TELEGRAM_API_URL", twin.url)
    monkeypatch.setenv("TELEGRAM_WEBHOOK_URL", "https://news.example/api/telegram/webhook")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", WEBHOOK_SECRET)
    async with app.router.lifespan_context(app):
        assert (twin.webhook_url, twin.webhook_secret) == ("https://news.example/api/telegram/webhook", WEBHOOK_SECRET)
        assert [method for method, _ in twin.calls] == ["setWebhook", "setMyCommands", "setMyDescription",
                                                        "setMyShortDescription", "setChatMenuButton"]
        assert set(twin.allowed_updates) == {"message", "callback_query"}   # інакше кнопки мовчать
    assert twin.webhook_url                                              # після зупинки webhook на місці
```

`bot_api` — клієнт адміна з JWT, тож перший тест перевіряє і те, що JWT тут нічого не дає. Секрет без останнього символу (`WEBHOOK_SECRET[:-1]`) — теж `401`. Ще у файлі: відповідь на `/help` із секретом, натискання кнопки «Старіші ➡️» через webhook (`editMessageText` того самого повідомлення), `400` на чуже тіло і `503` без бота.

```text
$ pytest -q tests/integration/test_telegram_webhook.py
8 passed in 1.94s
```

## Звідки взялося { #origin }

Основа — webhook зі стартового шаблону бекенду бота (`backend/api/webhook.py`, `backend/app.py`). Що змінилося:

- **секрет у шляху `/webhook/{SECRET}` + заголовок, порівняння `!=`** → шлях без секрету; заголовок `X-Telegram-Bot-Api-Secret-Token` через `verify_secret_token` кроку 8. Шлях потрапляє в журнали, а `compare_digest` порівнює за сталий час;
- **`await dp.feed_update(...)` до відповіді** → відповідь `200` одразу, обробка — `BackgroundTasks`: Telegram, не дочекавшись відповіді, надсилає update повторно;
- **при зупинці — `await bot.delete_webhook()`** → webhook лишається: інакше перезапуск лишив би бота без update;
- **бот створюється завжди, `settings.validate()` вимагає `BOT_TOKEN`** → без `BOT_TOKEN` бота немає, API працює як у кроці 8;
- **бот зі своїм доступом до бази** → бот — клієнт API: у webhook через `ASGITransport`, у polling через `API_URL`;
- **`TELEGRAM_WEBHOOK_SECRET` без перевірки** → 32–256 символів `A-Z a-z 0-9 _ -`, інакше застосунок не стартує.

Поглиблено: Bot API — [getUpdates](https://core.telegram.org/bots/api#getupdates), [setWebhook](https://core.telegram.org/bots/api#setwebhook), [Marvin's Patent Pending Guide to All Things Webhook](https://core.telegram.org/bots/webhooks); aiogram — [webhook](https://docs.aiogram.dev/en/latest/dispatcher/webhook.html).

## Правило { #rule }

!!! tip "Правило"
    Polling — для розробки, webhook — для сервера, ніколи одночасно. Webhook — публічний ендпоінт без JWT, тож його захист — секрет у заголовку, порівняний `compare_digest`, і перевіряється він **до** розбору тіла. Відповідай `200` одразу, обробляй після відповіді, а webhook при зупинці не видаляй. `allowed_updates` бери з диспетчера, а не пиши руками.

## Підсумок { #summary }

1. **Polling** — бот питає `getUpdates`, окремий процес, по дані — HTTP на `API_URL`.
2. **Webhook** — Telegram робить `POST`, бот у процесі API, по дані — `ASGITransport`.
3. **Налаштування перевіряються на старті**: `https://`, секрет 32–256 символів, `WEBAPP_URL`, `BOT_ADMIN_IDS` лише з адмінкою.
4. **Ендпоінт webhook**: `503` → `401` → `400` → `200` і обробка після відповіді.
5. **Webhook не видаляється при зупинці**; polling сам викликає `deleteWebhook`.

## Довідка { #reference }

| | Polling | Webhook |
|---|---|---|
| Хто ініціює | бот питає Telegram `getUpdates` («є нові?») | Telegram сам робить `POST` на нашу адресу |
| Що потрібно | лише вихід в інтернет | публічна адреса з `https://` |
| Де в `news_hub` | `python -m news_hub.bot` | `POST /api/telegram/webhook` у FastAPI |
| Як бот дістає дані | HTTP на `API_URL` | `httpx.ASGITransport(app)` |
| Одночасно | ні: поки webhook увімкнено, `getUpdates` → `409 Conflict` | |

| Відповідь ендпоінта | Коли |
|---|---|
| `503` | бота немає (`BOT_TOKEN` не задано) або він у режимі polling |
| `401` | секретного заголовка немає або він не збігається |
| `400` | тіло — не update Telegram |
| `200 {"ok": true}` | update прийнято, обробка — після відповіді |

## Перевір себе { #check }

1. Ти запустив `python -m news_hub.bot` на ноутбуці, а на сервері в цей час працює API з webhook. Що станеться з ботом на сервері?
2. Чому `TELEGRAM_WEBHOOK_URL=http://…` дозволено, лише коли задано `TELEGRAM_API_URL`?
3. Хтось надіслав на `/api/telegram/webhook` справжній update, але без заголовка. Що він отримає і чи дійде update до бота?

??? success "Відповіді"

    1. Polling-бот на старті викличе `deleteWebhook`, і сервер перестане отримувати update: Telegram тепер віддає їх лише через `getUpdates`, тобто на ноутбук. Повернути — перезапустити API (він знову викличе `setWebhook`). Тому один токен — один режим; для розробки краще окремий бот від @BotFather.
    2. Справжній Telegram надсилає webhook лише на `https://`. `TELEGRAM_API_URL` означає «не справжній Telegram» (двійник чи локальний сервер Bot API), і там `http://` дозволено для локальної перевірки.
    3. `401 неправильний секрет webhook`. Тіло навіть не розбирається, update до бота не доходить — це перевіряє `test_wrong_secret_is_401` (`twin.sent() == []`).

**Далі:** [Контрольна точка](checkpoint.md) — тести кроку, практика, самоперевірка.
