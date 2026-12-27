---
title: "Тести FastAPI проєкту: що перевіряють, а що пропускають"
description: "Розбір 617 тестів застосунку на FastAPI: unit, integration, docker і llm, що в них справжнє, а що підмінене, який файл що ловить і де вони запускаються."
---

# Тести FastAPI проєкту: що перевіряють, а що пропускають

**Коротко.** Зелені тести гарантують лише те, що вони справді перевіряють. Тому для кожного набору питай, що в ньому підмінене: з SQLite ти нічого не знаєш про PostgreSQL, з підробленою моделлю – про справжній API. Тут 321 швидкий unit-тест, 288 інтеграційних і ще 8, які запускають окремо.

> News Hub Deep Dive · сторінка 5 з 6. Код: [`steps/12_ci_cd/tests/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/tests),
> [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/pytest.ini),
> [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml).
> Теорія: [Частина VII. Тестування API](../07_testing/README.md), [крок 5](../tutorials/05_api_testing/index.md).

> **Що ти винесеш з цієї сторінки.** Ти знатимеш, що в 617 тестах справжнє, а що підмінене, і тому — чого тести
> **не бачать**; що ловить кожен з 39 тестових файлів; якими двійниками замінено мережу, модель і Telegram; які
> тести варто знати на ім'я; і де саме тести запускаються — локально і в кожному з семи jobs CI.

## Задача { #task }

П'ятниця, вечір. Дмитро змінив одну функцію в `events.py` — як рахується вага події для «Головне
зараз». Локально `pytest` зелений. Але Дмитро хоче знати: чи справді його зміну перевірив **хоч один** тест? І
чи не зламав він бот, який показує ці самі події?

617 тестів у 39 файлах — забагато, щоб тримати в голові. Ця сторінка відповідає на три питання:

1. **Що в тестах справжнє, а що підмінене** — і чого тому тести не бачать.
2. **Що ловить кожен файл** і які модулі він покриває.
3. **Де тести запускаються** — локально і в кожному job CI.

??? question "Подумай: «усі тести зелені» — що саме це гарантує, а що ні?"
    Гарантує рівно те, що тести **перевіряють**, і на тих даних і підмінах, з якими вони працюють. Якщо всі
    тести ходять у SQLite, зелений `pytest` нічого не каже про PostgreSQL. Якщо модель — `FakeLLM`, нічого не
    каже про те, чи приймає Gemini наш формат запиту. Якщо тестова база створюється з `create_all`, нічого не
    каже про міграції.

    Тому питання «що покрито» завжди йде в парі з «чим підмінено». Для Дмитра відповідь —
    [нижче](#modules): `events.py` прямо імпортують чотири тестові файли, серед них `test_event_rank.py` — саме
    про вагу події.

## Цифри { #numbers }

Усе — з запусків на фінальному коді (час — на одному ноутбуці, у CI інший):

| Команда | Результат |
|---|---|
| `pytest --collect-only -m ""` | 617 тестів: unit 321, integration 288, docker 6, llm 2 |
| `pytest -q` | `609 passed, 8 deselected in 42.24s` |
| `pytest -m unit -q` | `321 passed, 296 deselected in 4.43s` |
| `pytest -m integration -q` | `288 passed, 329 deselected in 40.13s` |
| `mypy --strict news_hub` | `Success: no issues found in 43 source files` |
| `pytest -m docker`, `pytest -m llm`, PostgreSQL, `supply-chain` | для цієї сторінки **не перезапускались** — що вони перевіряють, описано [нижче](#ci) |

`8 deselected` у звичайному запуску — це 6 тестів образу і 2 справжні виклики LLM: `pytest.ini` вимикає їх
за замовчуванням (`addopts = -m "not llm and not docker"`).

??? question "Подумай: unit-тестів більше, ніж інтеграційних (321 проти 288), але unit проходять за 4 с, а інтеграційні — за 40. Звідки така різниця?"
    Unit-тест викликає одну функцію: без застосунку, без бази, без HTTP. Інтеграційний — піднімає FastAPI з
    `lifespan`, створює таблиці, шле запит через усі middleware, пише й читає SQLite, а тести бота ще й ганяють
    aiogram через двійника Telegram і справжній API. Кожен такий тест у середньому приблизно вдесятеро дорожчий.

    Звідси й порядок у CI: спершу `pytest -m unit` (падає за секунди, якщо зламано щось базове), потім усе.
    І звідси правило для нових тестів: логіку, яку можна перевірити функцією, — перевіряй функцією
    ([Тестові шари](../tutorials/05_api_testing/test_layers.md)).

## Як тести поділено { #layers }

Маркер ставить **папка**, а не декоратор у кожному файлі — `tests/conftest.py`:

```python title="tests/conftest.py (фрагмент)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Маркер з назви папки: не треба пам'ятати про @pytest.mark.unit у кожному файлі."""
    for item in items:
        for layer in ("unit", "integration", "docker"):
            if f"{Path('tests') / layer}" in str(item.path):
                item.add_marker(getattr(pytest.mark, layer))
```

Маркер `llm` тести `tests/live/` ставлять собі самі. Як це з'явилось — [крок 5](../tutorials/05_api_testing/test_layers.md).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    U["unit · 321<br>функція чи клас"] --> I["integration · 288<br>API + база + Redis + бот"]
    I --> D["docker · 6<br>образ і контейнер"]
    I --> L["live · 2<br>справжня модель"]
    CI["CI: smoke.sh<br>увесь стек через nginx"] -.-> D

    class U success
    class I step
    class D,CI decision
    class L warning
```

### Що справжнє, а що підмінене { #what-is-real }

Тест — як репетиція вистави. Декорації можуть бути з картону, але якщо актор забув текст — це видно одразу.
Важливо знати, що на репетиції **картонне**: саме там прем'єра може піти не так.

| Шар | Справжнє | Підмінене | Чого тому не бачить |
|---|---|---|---|
| `unit` | код однієї функції чи класу; `fakeredis` у тестах breaker і кешу | мережа (мок `session.get`), база, `FakeLLM`, сторінки — HTML- і RSS-фікстури | SQL, порядок middleware, `Depends` |
| `integration` | застосунок FastAPI цілком: middleware, `Depends`, `lifespan`, SQL на SQLite (або PostgreSQL), aiohttp проти локальних серверів, aiogram проти двійника, бот через справжній API, WebSocket | база — SQLite у пам'яті з `create_all`, Redis — fakeredis, LLM — `FakeLLM`, Telegram — двійник, rbc.ua — `fake_scraper`, світові стрічки й Google Новини — збережені відповіді | міграції, nginx, образ, справжні провайдери |
| `docker` | `docker build`, `docker run`, `docker stop`, `alembic upgrade head` на томі | нічого не підмінено, але без PostgreSQL і nginx | Compose, мережі, nginx |
| `live` | справжній Gemini (або Anthropic) | — | — (за це й платимо) |
| CI `smoke.sh` | увесь стек Compose через nginx: PostgreSQL, Redis, `migrate`, `api`, `nginx`, WebSocket, Mini App | `.env` з випадковими секретами | Telegram, LLM |

Головна межа: **тести не застосовують міграцій** — тестову базу створює `Base.metadata.create_all`
([Модель даних](data_model.md#migrations)). Міграції ловлять `alembic check` у CI, `test_migrations_run_on_a_volume`
і `migrate` у smoke-тесті.

## Фікстури і двійники { #fixtures }

`tests/integration/conftest.py` — серце інтеграційних тестів. Він ставить змінні середовища **до** імпорту
застосунку (`REDIS_URL`, `JWT_SECRET`, `ADMIN_PASSWORD_HASH` з 4 раундами bcrypt замість 12, `WEBHOOK_SECRET`) і
підміняє три залежності (`TestDatabase.install`). База за замовчуванням — `sqlite+aiosqlite://` у пам'яті з
`StaticPool` (одне з'єднання на тест: SQLite у пам'яті живе, поки з'єднання відкрите).

| Фікстура | Що дає | Що підміняє |
|---|---|---|
| `html` (`tests/conftest.py`) | `html("demo_newsline")` → вміст `tests/fixtures/demo_newsline.html` | мережу для парсера |
| `anon` | `TestClient` **без** токена — «будь-хто в інтернеті» | `get_db` → тестова база, `get_session_factory` → та сама база для фонових задач, `get_scrapers` → `fake_scraper`; `app.state.llm = FakeLLM()`; `flushdb` |
| `client` | той самий `TestClient`, але з `Authorization: Bearer <токен адміна>` | — |
| `aclient` | `httpx.AsyncClient` + `ASGITransport`, адмін; `lifespan` запускається вручну | те саме, що `anon` |
| `fake_llm` | `FakeLLM` зі сценарієм: `fake_llm.replies.extend([...])`, промпти — `fake_llm.calls` | `get_llm_client` |
| `twin` | двійник Telegram Bot API на `127.0.0.1` | api.telegram.org |
| `telegram` | `BotHarness`: справжній диспетчер бота; дані — з **того самого API** через `NewsHubClient` + `ASGITransport` над тестовою базою; `say("/news")` — повідомлення, `press(...)` — натискання кнопки | `app.state.bot` — бот на двійнику (сповіщення після збору йдуть туди) |
| `bot_api` | `aclient` з увімкненим ботом на двійнику — як після `lifespan` з `BOT_TOKEN` і webhook | `app.state.bot`, `dispatcher`, `telegram` |

??? question "Подумай: фікстура `telegram` могла б просто дати боту тестову сесію бази — простіше й швидше. Навіщо ганяти кожну кнопку через HTTP-клієнт?"
    Бо так бот працює насправді — він [клієнт API](architecture.md#bot-client). Тест, що дав би боту сесію
    напряму, перевіряв би код, якого в продакшені немає. А так кожен тест бота перевіряє заразом і ендпоінт, і
    токен ролі `bot`, і ліміт на людину, і моделі відповіді в `bot/client.py`. Наприклад,
    `test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` можливий лише тому, що `/scrape` у боті справді
    проходить через `rate_limit` API.

### Двійники замість моків { #doubles }

Мок — це манекен: стоїть там, де треба, і каже те, що ти йому написав. Двійник — дублер, який знає правила
гри: на неправильний хід він відповість так само, як справжній гравець.

| Двійник | Де | Що відтворює | Що ловить, чого не зловив би мок |
|---|---|---|---|
| `FakeLLM` | `news_hub/llm.py:295` | сценарій відповідей і винятків, `demo_reply` з заголовка; з `name ≠ "fake"` API вважає його справжньою моделлю | скільки разів і з яким промптом викликали модель (`test_analysis.py::test_injection_does_not_change_instructions`) |
| двійник Telegram | `tests/telegram_twin.py` | формат Bot API, `401`, `403 bot was blocked`, `429 retry_after`, правила HTML, 4096 символів, доставка webhook із секретним заголовком | невалідний HTML у відповіді бота (`test_bot_formatting.py::test_twin_follows_html_rules`), розріз посеред тегу (`test_old_split_cuts_inside_markup`) |
| локальний aiohttp-сервер | `tests/integration/test_scraper_server.py`, `test_search_world.py` | справжні з'єднання, статуси, тайм-аути, байти | сторінка з одним битим байтом UTF-8 валила весь збір (`test_undecodable_page_does_not_kill_scrape`) — мок `text()` декодування не робить |
| локальний RSS-сервер + `FetchPolicy` | `tests/integration/test_sources_ssrf.py` | перенаправлення, типи вмісту, розмір | перенаправлення на внутрішню адресу перевіряється знову (`test_redirect_is_checked_again`) |
| збережені відповіді живих сайтів | `tests/fixtures/feeds/` (знято 10.12.2026) | RSS/Atom світових стрічок, видача Google Новин | розбір справжньої розмітки, а не вигаданої |
| fakeredis | `REDIS_URL=fakeredis://` | команди Redis у пам'яті процесу, pub/sub | — але **не** гонки: fakeredis не віддає керування циклу подій |

Межа fakeredis задокументована в самому тесті: `test_async_api.py::test_concurrent_requests_hit_rate_limit_exactly`
шле 10 запитів одночасно і чекає рівно 5 × `422` + 5 × `429`. «Наївний» лічильник (`GET`, потім `SET`) на
fakeredis теж пройде — ловить його лише справжній Redis (`TEST_REDIS_URL`).

## Що ловить кожен файл { #files }

Кількість — з `pytest --collect-only` (параметризовані тести рахуються окремо). Крок — де файл з'явився вперше.
Ця таблиця — довідник: шукай у ній свій модуль, а не читай підряд.

### `tests/unit/` — 321 { #unit }

| Файл | Тестів | Крок | Що ловить |
|---|---|---|---|
| `test_parser.py` | 9 | 5 | дві стратегії `parse_rbc_news` (контейнери, посилання), справжня розмітка rbc.ua, що парсер пропускає |
| `test_models.py` | 28 | 5 | `NewsItem`: поля з URL, формати часу, недопустимі значення, `is_rbc_host` (`fakerbc.ua`), `frozen`, знімок валідний |
| `test_pipeline.py` | 2 | 5 | конвеєр «парсер → модель» на обох фікстурах: кожна розібрана новина проходить `NewsItem` |
| `test_scraper.py` | 6 | 5 | `fetch_one` під моком: мережеві помилки → помилка сторінки, злиття сторінок без дублікатів, `patch` там, де використовується |
| `test_pravda.py` | 18 | 6 | специфікація для AI: RSS у порядку стрічки, чисті поля, київський час, без мережі, межові домени |
| `test_pravda_review.py` | 3 | 6 | що знайшла рецензія коду AI: категорія «2026», порожній `pubDate`, база поясів у Windows |
| `test_llm.py` | 46 | 7 | пул Gemini (наступна модель, 4xx — одразу стоп, мережа), Anthropic і Claude, `FakeLLM`, breaker (поріг, закриття, одночасні збої, без Redis), `make_llm` з env |
| `test_analysis.py` | 20 | 7 | `NewsAnalysis`, один повтор (× 7 невалідних відповідей), токени обох спроб, ін'єкція в заголовку, кеш і `PROMPT_VERSION` |
| `test_security.py` | 25 | 8 | bcrypt, токен туди-назад, прострочений, підроблені, налаштування з env, обрізаний хеш при старті, `LoginGuard`, адміни Telegram і помилка старту для поганого `BOT_ADMIN_IDS` |
| `test_safe_fetch.py` | 35 | 8 | `is_public_ip`, небезпечні URL, IPv4 всередині IPv6, явна `FetchPolicy` |
| `test_webhooks.py` | 15 | 8 | підпис HMAC повертає id доставки, відхилені підписи, `claim_delivery` — та сама доставка приймається один раз, секрет Telegram |
| `test_bot_formatting.py` | 33 | 9 | `esc`, `link`, `split_message`, `normalize_keyword`, `matches`, правила HTML двійника, `BotSettings` |
| `test_bot_input.py` | 38 | 9 | чисті функції бота-фронтенду: розбір тексту (`/news 3` = «новини 3» = кнопка), «15 хв тому» за Києвом, підпис `initData` Mini App, `Origin` для WebSocket, змінні середовища нових можливостей |
| `test_search_sources.py` | 28 | 9 | реєстр сайтів, мова `en`, загальний розбір RSS/Atom, розгортання пошукового запиту |
| `test_lead.py` | 12 | 9 | лід зі стрічки сайту чи сторінки статті — чисті функції, без мережі |
| `test_event_rank.py` | 3 | 9 | «Головне зараз»: вага події (`events.score`, `events.rank`) на рядках `NewsRow` у пам'яті, без бази |

### `tests/integration/` — 288 { #integration }

| Файл | Тестів | Крок | Що ловить |
|---|---|---|---|
| `test_api.py` | 18 | 5 | список і фільтри, `422`, збір знімка, повторний збір нічого не додає, OpenAPI; завелике тіло → `413` (крок 8) |
| `test_crud.py` | 9 | 5 | `201` з полями з URL, `409` на той самий url, `PATCH` лише переданих полів, пошук без регістру й буквальний, `GROUP BY`, **невдалий COMMIT — `500`, а не `200`** |
| `test_db.py` | 4 | 5 | **справжній** `get_db` (не копія з conftest): COMMIT, ROLLBACK; гілка PostgreSQL у `make_engine` |
| `test_redis.py` | 17 | 5 | `X-Request-ID`, MISS → HIT, запис скидає кеш, `409` не скидає, `429` з `Retry-After`, ключ ліміту без TTL «лікується», фонова задача done / failed; Redis недоступний — стрічка й запис з бази, ліміт збору fail-open, вхід адміна `503`, `/health/ready` `503`; `500` з `X-Request-ID` |
| `test_async_api.py` | 3 | 5 | той самий API через `httpx.AsyncClient`, одночасні запити й rate limit |
| `test_scraper_server.py` | 5 | 5 | справжній aiohttp проти локального сервера: `gather` паралельний, черга — ні, `403`, тайм-аут, битий байт |
| `test_analyze_api.py` | 16 | 7 | аналіз через API: `db` / `cache` / `llm`, `force`, `502`, `503` без ключа, breaker `503` з `Retry-After`, пакетна задача, ліміт аналізу |
| `test_admin_api.py` | 49 | 8 | **кожен** маршрут поза `PUBLIC` вимагає токена; анонім → `401`, `403` для чужої ролі, прострочений і непідписаний токен, перебір пароля → `429`, `LoginGuard`, `Cache-Control: no-store`, заголовки безпеки на кожній відповіді, `DOCS_ENABLED`, `503` без налаштувань |
| `test_sources_ssrf.py` | 14 | 8 | RSS-джерела: небезпечні адреси не зберігаються, перенаправлення перевіряються знову, не RSS → `502`, імена, що резолвляться всередину |
| `test_webhooks_api.py` | 9 | 8 | підписаний webhook без JWT, відхилені, точний повтор → `200` з тим самим `job_id`, переслана доставка з новим підписом не запускає збір удруге, підпис перевіряється **до** JSON |
| `test_bot.py` | 41 | 9 | aiogram по-справжньому, «Telegram» — двійник, дані — API через `ASGITransport`: команди й кнопки, FSM-форми, підписки, `/scrape` лише адміну і з тим самим лімітом збору, що й API, екранування, rate limit відповідає один раз |
| `test_bot_api.py` | 12 | 9 | ролі токена, `X-Bot-User` ділить ліміт лише з токеном бота, підписки, налаштування чату, чесні відповіді без моделі, «простіше», питання, дайджест, Mini App (`initData`), збирач раз на інтервал і з лімітом збору, розклад переживає збій задачі |
| `test_notify.py` | 6 | 9 | нові новини — підписникам один раз, `403` → підписки видалено, `429` → повтор, багато збігів — кілька валідних повідомлень |
| `test_telegram_webhook.py` | 10 | 9 | `lifespan` ставить webhook і не видаляє його, неправильний секрет `401`, не update `400`, **API стартує, коли Telegram лежить** |
| `test_topics_events.py` | 13 | 9 | «Тиша замість потоку» (теми своїми словами) і «Одна подія — одна картка»: `insert_new` → COMMIT → `fanout_for` — той самий шлях, що в зборі |
| `test_events_top.py` | 13 | 9 | Mini App: «Головне зараз», хронологія події, «🔍 Що кажуть джерела» |
| `test_search_world.py` | 22 | 9 | пошук («біткоїн» → «Біткоїну», bitcoin, мережа) і світові стрічки з перекладом — на збережених відповідях; веб-пошук без Redis — без ліміту |
| `test_descriptions.py` | 8 | 9 | короткий опис у стрічці: лід, опис від моделі під час збору, дозаповнення старих новин, показ у боті |
| `test_analytics.py` | 9 | 9 | «📊 Аналітика»: фіксовані дані → точні числа, ендпоінт, кеш, знімки днів, перевірка чисел у тексті моделі |
| `test_live.py` | 7 | 9 | WebSocket `/ws/news`: після збору клієнти отримують новини, відключений клієнт не ламає розсилку, нічого нового — нічого не надіслано, чужий `Origin` відхилено, ліміт з'єднань |
| `test_health.py` | 3 | 10 | `/health/ready`: база й Redis відповідають; база впала → `503`, але процес живий; Redis упав → `503` |

### `tests/docker/` і `tests/live/` { #docker-live }

| Файл | Тестів | Крок | Що ловить |
|---|---|---|---|
| `docker/test_image.py` | 6 | 10 | в образі немає `.env`, `.venv`, бази, кешу; немає dev-залежностей; користувач не root і не може змінити код; healthcheck `healthy`; `docker stop` — коректна зупинка; міграції на томі |
| `live/test_llm_live.py` | 2 | 7 | справжня модель приймає формат запиту і повертає валідний `NewsAnalysis` |

Поза цими папками — `tests/telegram_twin.py` (двійник, крок 9; запускається й окремо, `python -m tests.telegram_twin`,
сервіс `twin` у Compose) і `tests/factories.py`.

## Модуль → тести { #modules }

Які тестові файли **прямо** імпортують кожен модуль — вивід
[`examples/deep_dive/test_imports.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/test_imports.py)
(модуль `ast`, як граф на сторінці [Архітектура проєкту](architecture.md#imports)):

```text
$ python examples/deep_dive/test_imports.py steps/12_ci_cd
analysis          4  test_analysis, test_llm, test_llm_live, test_search_world
analytics         2  test_analytics, test_events_top
api              21  conftest, test_admin_api, test_analytics, test_analyze_api, test_api, test_async_api, test_bot, test_bot_api, test_crud, test_db, test_descriptions, test_events_top, test_health, test_live, test_notify, test_redis, test_search_world, test_sources_ssrf, test_telegram_webhook, test_topics_events, test_webhooks_api
assist            2  test_analytics, test_events_top
bot.__main__      0  —
bot.client        3  conftest, test_bot, test_descriptions
bot.factory       3  conftest, test_bot, test_bot_api
bot.formatting    4  test_bot, test_bot_formatting, test_bot_input, test_descriptions
bot.handlers      1  test_bot
bot.keyboards     0  —
bot.middlewares   0  —
bot.parsing       1  test_bot_input
bot.settings      4  conftest, test_bot_api, test_bot_formatting, test_bot_input
bot.views         1  test_descriptions
cache             1  test_health
collector         5  test_bot_api, test_bot_input, test_descriptions, test_events_top, test_search_world
db                4  conftest, test_crud, test_db, test_health
describe          1  test_search_world
digest            0  —
events            4  test_bot_input, test_event_rank, test_events_top, test_topics_events
jobs              0  —
lead              2  test_descriptions, test_lead
live              1  test_bot_input
llm              12  conftest, test_analysis, test_analytics, test_analyze_api, test_bot, test_bot_api, test_descriptions, test_events_top, test_llm, test_llm_live, test_search_world, test_topics_events
middleware        8  test_admin_api, test_analyze_api, test_async_api, test_bot, test_bot_api, test_events_top, test_redis, test_search_world
models           13  test_analysis, test_bot, test_bot_api, test_bot_input, test_descriptions, test_lead, test_models, test_pipeline, test_pravda, test_pravda_review, test_search_sources, test_search_world, test_topics_events
notify            5  test_bot, test_bot_api, test_bot_formatting, test_descriptions, test_notify
parser            4  conftest, factories, test_parser, test_pipeline
repository        8  test_bot, test_bot_api, test_bot_formatting, test_bot_input, test_descriptions, test_notify, test_search_world, test_topics_events
rss               5  test_lead, test_pravda, test_pravda_review, test_search_sources, test_sources_ssrf
safe_fetch        4  test_lead, test_safe_fetch, test_search_world, test_sources_ssrf
scraper           5  conftest, test_api, test_redis, test_scraper, test_scraper_server
search            2  test_search_sources, test_search_world
security          6  conftest, test_admin_api, test_bot_api, test_search_world, test_security, test_topics_events
sites             2  test_search_sources, test_search_world
snapshot          4  test_analysis, test_bot, test_llm_live, test_models
tables            5  test_analytics, test_db, test_event_rank, test_events_top, test_topics_events
topics            1  test_topics_events
webapp_auth       2  test_bot_api, test_bot_input
webhooks          2  test_webhooks, test_webhooks_api
websearch         3  test_lead, test_search_sources, test_search_world
```

??? question "Подумай: `jobs`, `digest`, `bot.middlewares`, `bot.keyboards` — нуль прямих імпортів. Отже, вони не протестовані?"
    Протестовані — **через API чи бота**. Ніхто не імпортує `jobs.py`, але `POST /api/scrape/jobs` у
    `test_redis.py`, `test_analyze_api.py`, `test_webhooks_api.py` запускає саме `run_scrape_job` і
    `run_analyze_job`. `bot.middlewares` і `bot.keyboards` працюють у кожному тесті `test_bot.py` (диспетчер
    збирає `create_dispatcher`). `digest.py` — у `GET /api/digest` і кнопці дайджесту в боті.

    Цей вивід показує лише **прямі** імпорти — це нижня межа покриття, а не повна картина. Повну дав би
    `pytest --cov` (у проєкті не налаштований). Єдиний модуль, який справді не запускає жоден тест, —
    `bot/__main__.py`: він лише збирає те, що тестується окремо (`create_bot`, `create_dispatcher`, `make_redis`,
    `load_admin_settings`), і викликає `dp.start_polling`. Його перевіряють вручну на двійнику.

## Тести, які ловлять те, чого не видно { #notable }

Кілька тестів варто знати на ім'я — кожен з'явився після справжньої помилки або щоб її не допустити:

| Тест | Що ловить |
|---|---|
| `test_crud.py::test_failed_commit_is_500_not_200` | без `scope="function"` COMMIT ішов би **після** відповіді — клієнт отримав би `200`, а даних немає |
| `test_admin_api.py::test_every_other_endpoint_requires_admin` | обходить усі маршрути `app.routes`; новий ендпоінт без `require_admin` / `require_bot` / `require_reader` і без запису в `PUBLIC` — червоний тест |
| `test_redis.py::test_rate_limit_key_without_ttl_heals` | ключ ліміту без TTL (процес упав між `INCR` і `EXPIRE`) не блокує клієнта назавжди |
| `test_redis.py::test_failed_write_keeps_cache` | `409` не скидає кеш |
| `test_async_api.py::test_concurrent_requests_hit_rate_limit_exactly` | гонка лічильника — лише на справжньому Redis |
| `test_security.py::test_truncated_hash_fails_at_startup` | обрізаний `$2b$12` з `.env` без лапок — помилка при старті, а не `500` на вході |
| `test_telegram_webhook.py::test_api_starts_while_telegram_is_down` | недоступний Telegram не зупиняє старт API (крок 11) |
| `test_scraper_server.py::test_undecodable_page_does_not_kill_scrape` | один битий байт UTF-8 не губить новини решти сторінок |
| `test_bot_formatting.py::test_old_split_cuts_inside_markup` | старе розбиття «кожні N символів» різало `<b>…</b>` навпіл — Telegram відхилив би обидві частини |
| `test_pravda_review.py::test_item_without_category_is_not_named_after_year` | код AI брав другий сегмент URL і для pravda.com.ua → категорія «2026» |
| `test_admin_api.py::test_login_lockout_counts_failures_per_name_from_any_address` | ліміт на адресу не бачить підбору з тисячі адрес — 20 невдач на ім'я закривають вхід навіть з правильним паролем, а інше ім'я — ні |
| `test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice` | старий захист (ключ — підпис) пропускав повтор з новим часом: збір запускався двічі |
| `test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` | `/scrape` у боті не обходить ліміт збору API |
| `test_bot_api.py::test_bot_user_header_splits_the_limit_only_with_bot_token` | `X-Bot-User` без токена бота ігнорується — інакше будь-хто обходив би ліміт, вигадуючи id |

## Ті самі тести на справжніх серверах { #real-servers }

Інтеграційні тести вміють працювати і з SQLite + fakeredis, і з PostgreSQL + Redis — адреси беруться з
`TEST_DATABASE_URL` і `TEST_REDIS_URL`:

```bash
docker run -d --rm --name pg -e POSTGRES_DB=news_hub_test -e POSTGRES_USER=news -e POSTGRES_PASSWORD=news \
    -p 127.0.0.1:5432:5432 postgres:16-alpine
docker run -d --rm --name redis -p 127.0.0.1:6379:6379 redis:7-alpine
export TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test
export TEST_REDIS_URL=redis://localhost:6379/15            # база 15 очищується перед кожним тестом
DATABASE_URL=$TEST_DATABASE_URL alembic upgrade head && DATABASE_URL=$TEST_DATABASE_URL alembic check
pytest -q
```

Так працює job `postgres` у CI. Для цієї редакції сторінки запуск на PostgreSQL не повторювали — тут лише
команди; результат дає CI.

!!! warning "Годинник машини і `401 недійсний токен`"
    На попередній версії проєкту тести з токеном зрідка падали на PostgreSQL з `{'detail': 'недійсний токен'}` —
    щоразу інший тест, а окремо кожен проходив. Причина була не в коді, а в годиннику: під WSL2 системний час
    відскакував назад, і PyJWT відхиляв токен, у якого `iat` (час видачі) «в майбутньому»
    (`ImmatureSignatureError`, підклас `InvalidTokenError`). Тепер це враховано в коді: `decode_token`
    (`security.py:203`) передає `leeway=CLOCK_SKEW_SECONDS` (10 с), а коментар у `security.py:51` пояснює чому:
    бот в іншому контейнері чи процес на іншому ядрі можуть мати годинник трохи позаду. Якщо `401` все ж
    з'являється — порівняй `time.time()` з `time.monotonic()` у циклі.

## CI: які тести де запускаються { #ci }

`.github/workflows/news_hub.yml` запускається на кожен PR, що змінює `steps/12_ci_cd/**`, сам workflow або
`.gitleaks.toml`, і на push у `main`. Сім jobs — і кожен відповідає на **своє** питання:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    T["tests<br>Python 3.11 · 3.13"] --> D["docker<br>образ + smoke"]
    T --> P["publish<br>ghcr.io"]
    M["min-versions<br>uv lowest-direct"] --> P
    PG["postgres<br>Alembic + PostgreSQL"] --> P
    TY["types<br>mypy --strict"] --> P
    SC["supply-chain<br>lock · pip-audit · gitleaks"] --> P
    D --> P
    P --> MAIN{"push у main?"}
    MAIN -->|"так"| IMG["образ<br>sha + latest"]
    MAIN -->|"ні"| SKIP["пропущено<br>PR"]

    class T,M,PG,TY,SC step
    class D decision
    class P success
    class MAIN decision
    class IMG success
    class SKIP warning
```

| Job | Що запускає | Які тести | Що ловить, чого не ловлять інші |
|---|---|---|---|
| `tests` (матриця 3.11, 3.13) | `pytest -m unit -q`, потім `pytest -q` | 321, потім 609 | синтаксис і поведінка на найстарішому й найновішому Python |
| `min-versions` | `uv pip install --resolution lowest-direct -r requirements-dev.txt`, `pytest -q` | 609 | нижні межі в `requirements.txt` неправдиві (так у кроці 5 знайшлась вада `parser.py` з `beautifulsoup4 4.12`) |
| `postgres` | `alembic upgrade head`, `alembic check`, `pytest -q` з `TEST_DATABASE_URL` / `TEST_REDIS_URL` | 609 | міграції, SQL PostgreSQL, гонки на справжньому Redis |
| `types` | `mypy --strict news_hub` | — | типи (43 файли) |
| `supply-chain` («залежності й секрети») | `uv pip compile … --generate-hashes` + перевірка, що `requirements.lock` не змінився; `uvx pip-audit==2.10.1 -r requirements.lock --require-hashes`; gitleaks v8.30.1 (у Docker) по **всій** історії git з `.gitleaks.toml` | — | `requirements.lock` розійшовся з `requirements.txt`; відома вразливість у будь-якому з 69 пакетів образу; секрет у будь-якому коміті — навіть видалений наступним |
| `docker` (`needs: tests`) | `pytest -m docker -q`, `scripts/make_env.py`, `scripts/smoke.sh` | 6 + smoke | образ, Compose, nginx, `migrate`, порти назовні, WebSocket через nginx |
| `publish` (`needs:` усі шість, лише push у `main`) | `docker/build-push-action` → `ghcr.io/<власник>/<репозиторій>/news_hub` | — | — |

??? question "Подумай: `tests` і `postgres` запускають ті самі 609 тестів. Хіба це не подвійна робота?"
    Тести ті самі, а **світ** різний. `tests` — SQLite у пам'яті й fakeredis: швидко, і перевіряє логіку на двох
    версіях Python. `postgres` — справжній PostgreSQL 16 і Redis 7: ловить те, чого SQLite не бачить (інший
    діалект `ON CONFLICT`, типи часу з поясом, гонку лічильника, яку fakeredis не відтворює), і перед тестами
    застосовує міграції. Одні тести, дві бази — дешевий спосіб перевірити, що код справді не залежить від бази.

`smoke.sh` — ще 12 перевірок поверх тестів: готовність через nginx, `/nginx-health`, вхід адміна, запис без токена
→ `401`, збір знімка → `news_saved: 168`, `{"count":168}` у PostgreSQL, `/docs` → `404` (`DOCS_ENABLED=false`),
`X-Content-Type-Options: nosniff` через nginx, `Server: nginx` без версії, WebSocket `/ws/news` через nginx →
`101`, Mini App `/app` → `200`, база й Redis без портів назовні.

`.gitleaks.toml` — правила gitleaks за замовчуванням плюс винятки для навчальних значень. Кожен виняток —
конкретне значення, а не ціла папка: справжній секрет у `tests/` чи `docs/` gitleaks знайде. Чому jobs саме такі
й у такому порядку — [крок 12](../tutorials/12_ci_cd/what_to_check.md),
[GitHub Actions needs: порядок і паралельні jobs](../tutorials/12_ci_cd/order_and_parallel.md).

## Довідка { #reference }

| Питання | Відповідь |
|---|---|
| скільки тестів | 617: unit 321, integration 288, docker 6, llm 2; звичайний запуск — `609 passed, 8 deselected` |
| що підмінено в інтеграційних | SQLite у пам'яті, fakeredis, `FakeLLM`, двійник Telegram, `fake_scraper`, збережені стрічки |
| чого тести не бачать | міграцій (їх ловить CI), nginx, справжніх провайдерів |
| хто тестує бота | `test_bot.py` через `BotHarness`: aiogram + двійник + справжній API |
| CI | 7 jobs; `publish` — лише після шести інших і лише на push у `main` |

## Що далі { #next }

[Як додати ендпоінт, міграцію чи кнопку бота у FastAPI](extending.md) — які з цих тестів зачепить твоя зміна і які треба дописати.

**Офіційна документація:** [Testing](https://fastapi.tiangolo.com/uk/tutorial/testing/) — `TestClient`; [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/uk/advanced/testing-dependencies/) — `dependency_overrides`; [pytest: Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) — підготовка даних.
