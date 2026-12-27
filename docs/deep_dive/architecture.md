---
title: "Архітектура FastAPI проєкту: процеси, шари, модулі"
description: "Архітектура застосунку на FastAPI на готовому прикладі: сервіси Docker Compose, що живе в процесі API, шари коду, хто кого імпортує і що вмикає конфігурація."
---

# Архітектура FastAPI проєкту: процеси, шари, модулі

**Коротко.** Розбирай проєкт згори: спершу які процеси працюють, потім що живе в кожному, і лише тоді модулі. Код тут поділено на шари: вхід, сценарії, перевірка даних, дані й інфраструктура. Вищий шар викликає нижчий, ніколи навпаки, і це можна перевірити пошуком за імпортами.

> News Hub Deep Dive · сторінка 1 з 6. Код: [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd) —
> [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml),
> [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py),
> [`news_hub/bot/client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/bot/client.py),
> [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md) кроку 12.
> Теорія: [Compose](../10_docker_and_ci/compose.md), [Залежності і lifespan](../03_fastapi_core/dependencies_lifecycle.md),
> [Telegram-боти](../09_integrations/telegram_bots.md).

> **Що ти винесеш з цієї сторінки.** Ти знатимеш, які процеси працюють у фінальній версії і як вони з'єднані; що
> саме виконується всередині процесу `api`, окрім ендпоінтів; чому бот не має власної бази; як код поділено на
> шари і як це перевірити графом імпортів; за що відповідає кожен з 43 модулів; і що зробить застосунок, коли
> змінної середовища немає або вона задана погано.

## Задача { #task }

Дмитро просить Тараса, який досі писав лише клієнт, про допомогу: «З'ясуй, чому після деплою бот
відповідає, а сповіщення підписникам не приходять». Тарас відкриває `steps/12_ci_cd` і бачить 43 файли
Python, `docker-compose.yml` на сім сервісів і `api.py` на дві тисячі рядків. З чого почати?

??? question "Подумай: з якого файлу ти почав би на місці Тараса — з `notify.py` (там же «сповіщення») чи з чогось іншого?"
    З `notify.py` почати можна, але ти швидко застрягнеш: там написано, **як** надіслати повідомлення, але не
    написано, **хто** і **коли** цю функцію викликає, у якому процесі і з якою конфігурацією. Помилка «після
    деплою» майже завжди сидить саме там: у процесі, що не запустився, у змінній, якої немає, у порядку старту.

    Тому почати варто згори: які процеси є → що живе в кожному → як поділено код → що вмикає конфігурація. Саме
    в такому порядку йде ця сторінка. (Відповідь для Тараса — наприкінці розділу [Що живе всередині `api`](#inside-api).)

Отже, три питання, і кожну відповідь перевіряємо кодом, а не пам'яттю:

1. **Які процеси працюють** і як вони з'єднані (Compose, мережі, порти, порядок старту).
2. **Як поділено код**: шари, модулі, хто кого імпортує.
3. **Що вмикає конфігурація**: які змінні середовища є, що буде без них і з поганим значенням.

## Процеси і сервіси { #services }

Уяви ресторан. Гість не заходить на кухню: він говорить з офіціантом біля входу. Офіціант передає замовлення
кухарям, кухарі беруть продукти з холодильника й комори. Комірник рано-вранці один раз приймає товар і йде
додому. Кожен має свою роль і свої двері.

| Ресторан | News Hub |
|---|---|
| офіціант біля входу — єдині двері для гостей | `nginx`: єдиний сервіс з портом назовні |
| кухня — тут готують усе | `api`: увесь HTTP API, фонові задачі, бот (webhook), розклад |
| холодильник і комора | `postgres` (довго) і `redis` (швидко, з терміном придатності — TTL) |
| комірник, що приходить один раз зранку | `migrate`: застосовує міграції й завершується |
| кур'єр, що працює окремо, але бере страви з кухні | `bot` (профіль `polling`): ходить в `api` по HTTP |

`docker compose up -d --build --wait` ([крок 11](../tutorials/11_compose_deploy/index.md)) піднімає п'ять сервісів;
ще два — лише з профілем:

| Сервіс | Образ / команда | Що робить | Мережі | Порти назовні |
|---|---|---|---|---|
| `postgres` | `postgres:16-alpine` | база; дані — у томі `pgdata` | `backend` | немає |
| `redis` | `redis:7-alpine` | кеш, лічильники лімітів, статус задач, breaker, стани FSM бота, канал живого оновлення | `backend` | немає |
| `migrate` | `news_hub:12`, `alembic upgrade head` | один раз застосовує міграції й завершується | `backend` | немає |
| `api` | `news_hub:12`, CMD образу (`uvicorn news_hub.api:app`) | HTTP API, фонові задачі, бот у режимі webhook, розклад, WebSocket | `backend`, `edge` | немає |
| `nginx` | `nginx:1.27-alpine` + `nginx/nginx.conf` | єдиний вхід ззовні; перезаписує `X-Forwarded-For`; `server_tokens off` | `edge` (адреса `${NGINX_IP:-172.28.0.10}`) | `${HTTP_PORT:-80}:80` |
| `bot` (профіль `polling`) | `news_hub:12`, `python -m news_hub.bot` | бот у режимі polling — окремим процесом, **клієнт** `api` (`API_URL: http://api:8000`) | `backend` | немає |
| `twin` (профіль `twin`) | `news_hub:12`, `python -m tests.telegram_twin` | двійник Telegram Bot API для локальної перевірки | `backend`, `edge` | `127.0.0.1:8081` |

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    OUT["інтернет<br>клієнт · Telegram"] -->|":80"| NG
    subgraph EDGE["мережа edge · типово 172.28.0.0/24"]
        NG["nginx<br>типово 172.28.0.10"]
    end
    subgraph BACK["мережа backend"]
        API["api<br>:8000"]
        PG[("postgres<br>:5432")]
        RD[("redis<br>:6379")]
        MIG["migrate<br>один раз"]
        BOT["bot<br>профіль polling"]
    end
    NG -->|"api:8000"| API
    API --> PG
    API --> RD
    MIG --> PG
    BOT -->|"HTTP API_URL"| API
    BOT -->|"ліміт · FSM"| RD

    class OUT,BOT step
    class NG,API decision
    class PG,RD success
    class MIG warning
```

Дві речі на цій схемі варто помітити.

Перша: `api` — єдиний сервіс у двох мережах. nginx бачить лише його, а база й Redis не бачать nginx. Портів бази й
Redis назовні немає зовсім — це перевіряє останній рядок `scripts/smoke.sh`
(`check "база й Redis без портів назовні"`). Для розробки їх відкриває `docker-compose.dev.yml` — лише на `127.0.0.1`.

Друга: стрілки від `bot` до `postgres` **немає**.

??? question "Подумай: бот показує новини, підписки, налаштування чату — усе це лежить у базі. Як він обходиться без з'єднання з PostgreSQL?"
    Він просить дані в `api`. У сервісі `bot` задано `API_URL: http://api:8000`, і кожна кнопка — HTTP-запит:
    `GET /api/news`, `POST /api/subscriptions/{chat_id}` тощо. Redis боту потрібен лише для двох речей, які
    стосуються самого бота: ліміт повідомлень від людини (`rate:bot:tg<id>`) і стан незакінченої форми FSM
    («напиши слово для підписки» → чекаємо наступне повідомлення).

    Це рішення кроку 9 ([структура бота](../tutorials/09_telegram_bot/bot_structure.md#bot-api)): одне джерело
    правил. Якби бот писав у базу сам, кожне правило (ліміт підписок, перевірка слова, хто адмін) довелося б
    тримати у двох місцях — і рано чи пізно вони розійшлися б. Як саме бот ходить в API — [нижче](#bot-client).

Порядок старту задають `depends_on` з умовами — і це не «спершу запусти», а «спершу дочекайся стану»:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    PG["postgres<br>pg_isready"] -->|"service_healthy"| MIG["migrate<br>alembic upgrade head"]
    MIG -->|"service_completed_successfully"| API["api<br>GET /health/ready"]
    RD["redis<br>redis-cli ping"] -->|"service_healthy"| API
    API -->|"service_healthy"| NG["nginx<br>GET /nginx-health"]
    API -->|"service_healthy"| BOT["bot<br>профіль polling"]
    RD -->|"service_healthy"| BOT

    class PG,RD,MIG step
    class API decision
    class NG,BOT success
```

??? question "Подумай: чому `bot` чекає саме `api: service_healthy`, а не `migrate` чи `postgres`?"
    Бо бот нічого не знає про базу — йому потрібен лише працюючий API. А `api` стає «healthy» тоді, коли
    `/health/ready` бачить і базу, і Redis — тобто міграції вже застосовано, бо `api` сам чекав
    `migrate: service_completed_successfully`. Ланцюжок дає ту саму гарантію, і боту не треба знати про
    сервіси, з якими він не розмовляє.

| Перевірка здоров'я | Де | Що питає | Чому саме так |
|---|---|---|---|
| `HEALTHCHECK` образу | `Dockerfile` | `GET /health` — процес живий | не торкається бази: падіння PostgreSQL не робить контейнер «unhealthy» ([крок 10](../tutorials/10_docker/health_shutdown.md)) |
| `healthcheck` сервісу `api` | `docker-compose.yml` | `GET /health/ready` — база й Redis відповідають | nginx і бот стартують, коли API справді може відповідати ([крок 11](../tutorials/11_compose_deploy/startup_order.md)) |
| `migrate`, `bot`, `twin` | `docker-compose.yml` | `healthcheck: disable: true` | порт 8000 вони не слухають — HEALTHCHECK образу завжди був би «unhealthy» |

## Що живе всередині процесу `api` { #inside-api }

Окремого worker-процесу немає. Усе, що «у фоні», виконується в тому самому процесі uvicorn — у тому самому циклі
подій, що й ендпоінти. Це п'ять різних видів роботи, і в кожного свій «будильник»:

| Що | Де в коді | Коли виконується |
|---|---|---|
| ендпоінти HTTP і WebSocket | `news_hub/api.py` | на кожен запит |
| фоновий збір і аналіз | `jobs.py` — `run_scrape_job`, `run_analyze_job` через `BackgroundTasks` | **після** відповіді клієнту |
| що робити з новими новинами | `NewsFanout` (`api.py:364`): події → канал Redis → підписники на слова → підписники на теми | після COMMIT збору — фоновою задачею запиту, з фонового збору або зі збирача |
| бот (режим webhook) | `POST /api/telegram/webhook` → `dispatcher.feed_update` через `BackgroundTasks` (`api.py:1464`) | після відповіді Telegram `{"ok": true}` |
| реєстрація бота в Telegram | `register_bot` (`api.py:185`) — `asyncio.create_task` | у фоні від старту, з повторами 1, 2, 5, 10, 30 с |
| слухач каналу живого оновлення | `live.listen` (`live.py:96`) — `asyncio.create_task` у `lifespan` | увесь час роботи процесу |
| цикл розкладу | `run_schedule` (`collector.py:294`): `Collector` (якщо `SCRAPE_INTERVAL_MINUTES`) і `MorningDigest` (якщо є бот) | щохвилини (`TICK = 60`); задача сама вирішує, чи пора |

Наслідок, який варто знати: задача з `BackgroundTasks` живе лише в пам'яті процесу. Якщо контейнер `api`
перезапуститься посеред збору, статус `job:<id>` у Redis так і лишиться `running` — коду, що підбирає незавершені
задачі, немає; ключ зникне сам через добу (`JOB_TTL`, `jobs.py:32`). Для навчального агрегатора це свідомо простіше
за чергу задач; коли задач стане багато або вони стануть довгими — це перше місце для окремого worker
([черги задач](../06_middleware_cache_jobs/background_jobs.md#queue)).

`lifespan` (`api.py:131`) збирає все, що потрібне на весь час роботи процесу, і кладе в `app.state`:

```mermaid
sequenceDiagram
    participant U as uvicorn
    participant L as lifespan
    participant S as app.state
    participant T as Telegram
    U->>L: старт
    L->>L: setup_logging()
    L->>S: admin, webhook_secret
    L->>S: redis = make_redis(), llm = make_llm()
    L->>S: live (WebSocket-клієнти), live_origins, webapp_url, web_fetch
    L->>L: create_task(live.listen) — слухати news:live
    L->>S: start_bot: bot, dispatcher, bot_client (лише з BOT_TOKEN)
    L-->>T: bot_setup = create_task(register_bot) — не чекаємо
    L->>L: create_task(run_schedule) — якщо є задачі
    L-->>U: yield — приймаємо запити
    U->>L: зупинка (SIGTERM)
    L->>L: cancel: розклад, слухач і bot_setup.cancel()
    L->>L: bot_client.aclose(), bot.session.close()
    L->>L: llm.aclose(), redis.aclose(), engine.dispose()
```

Webhook бота при зупинці **не** видаляється (коментар у `api.py:154`): під час перезапуску його вже міг поставити
новий процес. Engine бази в `app.state` не лежить — це змінна модуля `db.py`, як і `SessionFactory`.

??? question "Подумай: у кроці 1 сховище новин стало lifespan-залежністю — `Depends(get_store, scope="lifespan")`. Чому ж у фінальній версії Redis, клієнт LLM і бот лежать в `app.state`, а не в таких самих залежностях?"
    Бо `Depends` розв'язує FastAPI лише тоді, коли **обробляє ендпоінт**. А Redis потрібен і тим, хто
    ендпоінтом не є:

    - middleware `rate_limit` і `invalidate_cache` (`get_redis(request)` бере `request.app.state.redis`) —
      middleware виконується до маршрутизації, там немає `Depends`;
    - слухач `live.listen` і цикл розкладу — їх запускає сам `lifespan` через `asyncio.create_task`, поза
      будь-яким запитом;
    - фонові задачі після відповіді (`run_scrape_job`, `NewsFanout`) отримують Redis параметром.

    Ресурс, який ділять ендпоінти, middleware й фонові задачі, має одне місце життя — `app.state`, створений один
    раз у `lifespan`. Ендпоінти дістають його тонкою залежністю (`RedisDep = Annotated[Redis, Depends(get_redis)]`),
    тож тести однаково можуть підмінити його. Сховище кроку 2 потрібне було лише ендпоінтам — тому там
    lifespan-залежність простіша. Обидва способи — [Залежності і lifespan](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps),
    у тестах — [ресурси в `app.state`](../07_testing/testing_fastapi.md#app-state-resources).

А тепер відповідь для Тараса. Розсилку робить `NewsFanout`, а він існує **лише в процесі `api`**: і в режимі
webhook, і в режимі polling. Бот у polling — окремий клієнт без розсилки. Тож «бот відповідає, а сповіщень
немає» найчастіше означає, що `BOT_TOKEN` задано сервісу `bot`, але не сервісу `api` — і `notifier_for`
(`api.py:357`) повертає `None`, бо `app.state.bot` у `api` порожній. Саме про це попереджає коментар у
`bot/__main__.py`: «сповіщення підписникам, збір за розкладом і ранковий дайджест робить API — їм теж потрібен
`BOT_TOKEN` у середовищі API».

### Бот — клієнт API { #bot-client }

Бот не має свого SQL і своєї логіки: кожна кнопка — запит до того самого FastAPI, яким користуються Swagger,
Postman і Mini App (`bot/client.py`). Різниця між режимами — лише в тому, **як** запит доходить до API:

| Режим | Де живе бот | Як доходить запит | `transport` у `NewsHubClient` |
|---|---|---|---|
| webhook (`TELEGRAM_WEBHOOK_URL`) | у процесі `api` (`start_bot`, `api.py:162`) | `httpx.ASGITransport(app)` — у той самий застосунок, через усі middleware, **без мережі** | `ASGITransport` |
| polling (`python -m news_hub.bot`) | окремий процес (сервіс `bot`) | справжній HTTP до `API_URL` | звичайний |
| тести | у процесі тесту | `ASGITransport` над тестовою базою (фікстура `telegram`) | `ASGITransport` |

??? question "Подумай: бот у режимі webhook і так живе в процесі API. Навіщо йому HTTP-клієнт до самого себе? Чому не викликати `NewsRepository` напряму?"
    Бо тоді бот обійшов би все, що стоїть **між** клієнтом і даними: перевірку токена, ліміти, валідацію тіла,
    кеш, інвалідацію кешу після запису, заголовки безпеки. Кожне правило довелося б повторити в боті — а
    повторене правило рано чи пізно розходиться з оригіналом.

    `ASGITransport` передає запит застосунку як ASGI-виклик — без сокета, без nginx і без «запиту самому собі»
    через мережу. Але для FastAPI це звичайний запит: middleware, `Depends`, `require_bot` — усе спрацьовує. Ціна —
    кілька десятих мілісекунди на серіалізацію JSON туди й назад. Бот від цього не повільніший помітно, а правил —
    одне місце.

Хто бот для API? Пароля адміна він не знає. Він сам підписує короткі JWT ключем `JWT_SECRET` (`TokenSigner`,
`security.py:183`, токен живе 10 хвилин):

| Роль токена | Кому | Що відкриває | Як API рахує ліміт |
|---|---|---|---|
| `bot` | будь-якій людині в боті; її id — у заголовку `X-Bot-User` | службові ендпоінти бота (`require_bot`: підписки, теми, налаштування чату) і дії з моделлю (`require_reader`) | на людину: `rate_client` (`middleware.py`) бере `tg<X-Bot-User>`, але **лише** з перевіреним токеном ролі `bot` |
| `admin` | лише людям з `BOT_ADMIN_IDS` | те саме, що адміну в Swagger: збір, джерела | на людину |

Запуск ([`trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py)):
токен **адміна** на службовому ендпоінті бота отримує `403`, а той самий `NewsHubClient`, що й у боті, —
`201` і `200`:

```text
t25    GET    /api/subscriptions/1001                  → 403
       {"detail":"лише для Telegram-бота"}
t26    бот: subscribe(1001, 'бюджет') → id=1 keyword='бюджет' created=True
t27    бот: subscriptions(1001) → [Subscription(id=1, keyword='бюджет')]
```

```text
12:35:44 INFO news_hub: t25 GET /api/subscriptions/1001 → 403 3.1 ms
12:35:44 INFO news_hub: 3a2149a2 POST /api/subscriptions/1001 → 201 30.6 ms
12:35:44 INFO news_hub: f0534276 GET /api/subscriptions/1001 → 200 2.9 ms
```

Запити бота пройшли той самий `request_context`, що й запити `curl`: рядок журналу, `X-Request-ID`, час. Стан
незакінчених форм бота (FSM: «напиши слово» → чекаємо відповідь) лежить у Redis (`RedisStorage`,
`bot/factory.py:54`, `FSM_TTL = 3600`): переживає перезапуск і однаковий для всіх процесів. Подробиці —
[крок 9, структура бота](../tutorials/09_telegram_bot/bot_structure.md#client) і
[polling і webhook](../tutorials/09_telegram_bot/polling_webhook.md).

## Шари коду { #layers }

Повернімося в ресторан. Кухар не виходить до гостей, офіціант не стоїть біля плити, комірник не знає меню.
Кожен знає **своє** — і саме тому можна замінити одного, не переучуючи решту.

Код поділено так само: за тим, **що модуль знає**. Вищий шар викликає нижчий, ніколи навпаки:

| Шар | Модулі | Знає | Не знає |
|---|---|---|---|
| **Вхід** — HTTP, WebSocket, Telegram | `api.py`, `middleware.py`, `security.py` (залежності), `live.py` (`serve`), `bot/*` | запит, заголовки, статуси, `Depends`, update Telegram | SQL, як влаштовані провайдери LLM; бот — ще й базу взагалі |
| **Сценарії** — що робить застосунок | `api.collect`, `analysis.analyze_news`, `jobs.run_*`, `collector.Collector`, `notify.Notifier` / `MorningDigest`, `events.EventGrouper`, `topics.TopicNotifier`, `assist.*`, `describe.py`, `digest.build_digest`, `analytics.py` | порядок кроків: зібрати → перевірити → зберегти → розібрати по подіях → сповістити | HTTP (жоден не імпортує FastAPI; виняток — `api.collect`, що живе поруч з ендпоінтами в `api.py`) |
| **Межа довіри** — перевірка даних | `models.py` (`NewsItem`, `validate_news`), `analysis.NewsAnalysis`, моделі відповідей моделі в `assist.py`, моделі запитів в `api.py`, `webhooks.verify_signature`, `webapp_auth.verify_init_data`, `safe_fetch.check_url` | правила: домени, довжини, схема, підпис | звідки прийшли дані |
| **Дані й стан** | `repository.py`, `cache.NewsCache`, `analysis.AnalysisCache`, `jobs.JobStore`, `llm.CircuitBreaker`, `middleware.RateLimiter`, `security.LoginGuard`, `webhooks.claim_delivery` | SQL, ключі Redis | хто і навіщо їх викликав |
| **Інфраструктура й джерела** | `db.py`, `tables.py`, `parser.py`, `rss.py`, `scraper.py`, `snapshot.py`, `lead.py`, `sites.py`, `search.py`, `websearch.py`, `safe_fetch.safe_fetch`, `llm.GeminiClient` / `AnthropicClient` / `FakeLLM` | драйвери, SDK, HTML, RSS | бізнес-правила |

Перевірити поділ можна одним `grep`: хто імпортує фреймворки.

| Бібліотека | Модулі, що її імпортують |
|---|---|
| `fastapi` | `api.py`, `cache.py` (лише `Request` у `get_redis`), `middleware.py`, `security.py` |
| `starlette` | `live.py` (`WebSocket`), `middleware.py` (чистий ASGI) |
| `aiogram` | `api.py`, `notify.py`, `topics.py`, `bot/factory.py`, `bot/handlers.py`, `bot/keyboards.py`, `bot/middlewares.py`, `bot/views.py` |
| `sqlalchemy` | `analytics.py`, `api.py`, `collector.py`, `db.py`, `events.py`, `jobs.py`, `notify.py`, `repository.py`, `tables.py`, `topics.py` — **жодного** файлу з `bot/` |
| `aiohttp` | `llm.py`, `safe_fetch.py`, `scraper.py` |
| `httpx` | `api.py` (`ASGITransport` для бота), `bot/client.py`, `llm.py` |

??? question "Подумай: `notify.py` і `topics.py` імпортують `aiogram`, але лежать поза `bot/`. Це порушення шарів?"
    Ні, і причина цікава. Розсилка надсилає повідомлення в Telegram (`bot.send_message`), тож без `aiogram` їй не
    обійтися. Але викликає її **не бот**, а збір у процесі `api` — після кожного COMMIT нових новин. Якби розсилка
    лежала в `bot/`, пакет бота мав би знати базу (кому надсилати — це SQL). А так межа чиста: `bot/` — лише
    клієнт API без бази, а розсилка — сценарій API, який використовує `aiogram` як «поштаря».

`analysis.py`, `jobs.py`, `models.py`, `repository.py`, `collector.py` не знають FastAPI — тому ті самі
`analyze_news` і `NewsRepository` викликають і ендпоінт, і фонова задача, і збирач за розкладом. Шари —
домовленість: тесту, який забороняв би, скажімо, `import fastapi` у `repository.py`, у проєкті немає (у
Django-книзі такий є — `tests_architecture.py`). Ідею можна перенести: див. [Як додати новий код](extending.md#architecture-test).

## Хто кого імпортує { #imports }

Таблиця шарів — це те, як **задумано**. Граф імпортів — те, як **є**. Його отримано з коду, а не намальовано з
пам'яті: скрипт [`examples/deep_dive/imports.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/imports.py)
розбирає кожен файл `news_hub/` модулем `ast` (без імпорту, тож без побічних ефектів) і збирає внутрішні імпорти
(`from .x import …`, `from . import x`, `from news_hub.x import …`).

```python title="examples/deep_dive/imports.py (головне)"
def internal(p: Path) -> list[str]:
    me = modname(p)
    pkg = me if p.name == "__init__.py" else me.rsplit(".", 1)[0]
    out = set()
    for node in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            if node.level:                                         # from .x / from ..x / from . import x
                base = pkg.split(".")[: len(pkg.split(".")) - (node.level - 1)]
                if node.module:
                    out.add(".".join(base + [node.module]))
                else:
                    out.update(".".join(base + [alias.name]) for alias in node.names)
            elif node.module and node.module.startswith("news_hub"):
                out.add(node.module)
    return sorted(o for o in out if o.startswith("news_hub") and o != me)
```

```text
$ python examples/deep_dive/imports.py steps/12_ci_cd
news_hub ->
news_hub.analysis -> llm
news_hub.analytics -> sites, tables
news_hub.api -> analysis, analytics, assist, bot.client, bot.factory, bot.formatting, bot.settings, cache, collector, db, digest, events, jobs, lead, live, llm, middleware, models, notify, repository, rss, safe_fetch, scraper, search, security, sites, snapshot, tables, topics, webapp_auth, webhooks, websearch
news_hub.assist -> analysis, llm, sites, tables, websearch
news_hub.bot ->
news_hub.bot.__main__ -> bot.client, bot.factory, bot.settings, cache, security
news_hub.bot.client -> digest, middleware, security
news_hub.bot.factory -> bot.client, bot.handlers, bot.middlewares
news_hub.bot.formatting -> lead
news_hub.bot.handlers -> bot.client, bot.formatting, bot.keyboards, bot.parsing, bot.views, sites
news_hub.bot.keyboards ->
news_hub.bot.middlewares -> bot.client, middleware
news_hub.bot.parsing ->
news_hub.bot.settings -> bot.client
news_hub.bot.views -> bot.client, bot.formatting, bot.keyboards, digest, sites
news_hub.cache ->
news_hub.collector -> analysis, analytics, assist, cache, describe, events, lead, llm, middleware, models, parser, repository, rss, safe_fetch, scraper, sites, tables
news_hub.db ->
news_hub.describe -> assist, lead, llm, search
news_hub.digest -> repository
news_hub.events -> llm, repository, sites, tables
news_hub.jobs -> analysis, cache, llm, models, repository, scraper
news_hub.lead -> safe_fetch, search
news_hub.live -> repository
news_hub.llm ->
news_hub.middleware -> cache, security
news_hub.models -> lead, parser, sites
news_hub.notify -> bot.formatting, bot.views, digest, events, llm, repository
news_hub.parser ->
news_hub.repository -> analysis, db, models, search, sites, tables
news_hub.rss -> parser
news_hub.safe_fetch ->
news_hub.scraper -> parser
news_hub.search -> llm
news_hub.security ->
news_hub.sites ->
news_hub.snapshot -> parser
news_hub.tables -> db
news_hub.topics -> assist, bot.formatting, events, llm, repository, tables
news_hub.webapp_auth ->
news_hub.webhooks ->
news_hub.websearch -> lead, safe_fetch, search
```

`api.py` імпортує 32 з 42 інших модулів пакета — він точка збирання, тому на графі нижче його немає (інакше кожен вузол мав би
стрілку від нього). Повний граф з `collector.py` (17 імпортів) теж нечитабельний, тож нижче — лише пакет бота й
те, на що він спирається. Стрілка `A → B` означає «A імпортує B»:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    BMAIN["bot.__main__<br>polling"] --> BFAC["bot.factory"]
    BMAIN --> BCLI["bot.client<br>NewsHubClient"]
    BMAIN --> BSET["bot.settings"]
    BMAIN --> CACHE["cache"]
    BMAIN --> SEC["security"]
    BFAC --> BHAND["bot.handlers"]
    BFAC --> BMW["bot.middlewares"]
    BFAC --> BCLI
    BHAND --> BCLI
    BHAND --> BVIEW["bot.views"]
    BHAND --> BKB["bot.keyboards"]
    BHAND --> BPAR["bot.parsing"]
    BHAND --> BFMT["bot.formatting"]
    BHAND --> SITES["sites"]
    BVIEW --> BCLI
    BVIEW --> BKB
    BVIEW --> BFMT
    BVIEW --> DIG["digest"]
    BVIEW --> SITES
    BMW --> BCLI
    BMW --> MW["middleware<br>RateLimiter"]
    BSET --> BCLI
    BCLI --> DIG
    BCLI --> MW
    BCLI --> SEC
    BFMT --> LEAD["lead"]
    DIG --> REPO["repository"]

    class BMAIN,BFAC,BHAND,BMW,BVIEW,BKB,BPAR,BSET decision
    class BCLI success
    class MW,SEC,CACHE,SITES,BFMT,LEAD step
    class DIG,REPO warning
```

Що видно з графа (і що легко пропустити, читаючи файли по одному):

| Спостереження | Чому це важливо |
|---|---|
| Циклів немає; `api.py` не імпортує ніхто | зміна в `api.py` не може зламати імпорт інших модулів; тести імпортують `app` звідти |
| 13 модулів без внутрішніх імпортів: `parser`, `db`, `cache`, `llm`, `safe_fetch`, `security`, `sites`, `webhooks`, `webapp_auth`, `bot.keyboards`, `bot.parsing` (і порожні `news_hub`, `bot`) | це «листки» — їх тестують ізольовано (`tests/unit/`), без бази й Redis |
| з `bot.*` немає стрілок до `db`, `tables`, `api`; до `repository` — лише через `digest` | бот — клієнт API. `digest.py` імпортує `NewsRepository` для `build_digest`, який викликає лише API; бот бере з `digest.py` тільки модель відповіді `Digest`, щоб розібрати JSON `GET /api/digest`, і SQL не виконує ([Як додати новий код → тест на шари](extending.md#architecture-test) перевіряє саме це) |
| `bot.client → middleware`, `bot.middlewares → middleware` | клієнт бере назву заголовка `X-Bot-User` з того самого місця, де її читає `rate_client`; ліміт повідомлень бота — той самий `RateLimiter`, що й HTTP rate limit — один алгоритм, два входи |
| `notify → bot.formatting, bot.views`; `topics → bot.formatting` | розсилку викликає API після збору, але HTML для Telegram робить тими самими `esc` / `link`, що й бот: одне правило екранування |
| `repository → analysis → llm` | репозиторій бере тип `NewsAnalysis` з `analysis.py`, а той — `LLMClient` з `llm.py`: імпорт `repository` тягне SDK google-genai і anthropic. Якщо колись знадобиться легкий імпорт репозиторію — `NewsAnalysis` переїжджає в окремий модуль моделей |
| `collector` імпортує 17 модулів | збирач — другий «вхід» після `api`: він сам проходить увесь шлях збору (сторінки, RSS, лід, опис, події, аналіз, знімки аналітики) без HTTP-запиту |

## Карта модулів { #modules }

Тепер — кожен файл `news_hub/`: за що відповідає, у якому кроці з'явився (крок — перша папка `steps/`, де файл
є) і хто його викликає. Таблиця довга — це довідник, а не текст для читання підряд.

| Файл | Крок | Відповідальність | Головні імена | Хто викликає |
|---|---|---|---|---|
| `parser.py` | 1 | HTML rbc.ua → `list[RawNews]`, лише рядки, без перевірок | `RawNews`, `parse_rbc_news` | `scraper.py`, `snapshot.py`, `rss.py`, тести |
| `models.py` | 1 (змінено в 5, 6, 9) | межа довіри: `RawNews` → `NewsItem`; домени — з реєстру `sites.py` | `NewsItem`, `validate_news`, `is_rbc_host`, `is_allowed_host` | `api.py`, `jobs.py`, `collector.py`, `repository.py` |
| `snapshot.py` | 1 | знімок стрічки: `data/rbc_news_snapshot.json` (168 новин) → `list[RawNews]` | `load_snapshot` | `api.collect` (`source: snapshot`) |
| `scraper.py` | 1 | сторінки rbc.ua через aiohttp, разом або по черзі | `scrape_all_async`, `scrape_sequential`, `PageResult`, `ScrapeOutcome` | `api.get_scrapers`, `collector.py` |
| `api.py` | 2 (росте до 12) | застосунок FastAPI: `lifespan`, middleware, залежності, 48 ендпоінтів і WebSocket | `app`, `SessionDep`, `RepoDep`, `RedisDep`, `LLMDep`, `NewsFanout` | uvicorn, `fastapi dev`, тести |
| `db.py` | 3 | engine, `SessionFactory`, `Base`, сесія на запит | `make_engine`, `get_db` | `api.py`, `repository.py`, `migrations/env.py` |
| `tables.py` | 3 (7, 8, 9) | шість таблиць SQLAlchemy | `NewsRow`, `SourceRow`, `SubscriptionRow`, `ChatSettingsRow`, `TopicRow`, `AnalyticsDayRow` | `repository.py`, Alembic |
| `repository.py` | 3 (7, 8, 9) | увесь SQL | `NewsRepository`, `SourceRepository`, `SubscriptionRepository`, `ChatSettingsRepository`, `TopicRepository`, `NewNews` | `api.py`, `jobs.py`, `collector.py`, `notify.py`, `events.py`, `topics.py` |
| `cache.py` | 4 | клієнт Redis, кеш стрічки з версією | `make_redis`, `get_redis`, `NewsCache` | `api.py`, `middleware.py`, `jobs.py`, `collector.py`, `bot/__main__.py` |
| `middleware.py` | 4 (7, 8, 9) | `X-Request-ID`, журнал, заголовки безпеки, rate limit, інвалідація кешу, ключ ліміту на людину | `request_context`, `SecurityHeadersMiddleware`, `rate_limit`, `invalidate_cache`, `RateLimiter`, `LIMITS`, `rate_client` | `api.py`, `collector.py`, `bot/middlewares.py`, `bot/client.py` |
| `jobs.py` | 4 (7) | фонові задачі й їхній статус у Redis | `JobStore`, `JobStatus`, `run_scrape_job`, `run_analyze_job` | `api.py` |
| `rss.py` | 6 | RSS «Української правди» → `list[RawNews]` (написав AI за тестами-специфікацією) | `parse_pravda_rss`, `parse_feed` | `api.fetch_source`, `collector.py` |
| `llm.py` | 7 (9) | спільний інтерфейс провайдерів, breaker | `LLMClient`, `GeminiClient`, `AnthropicClient`, `FakeLLM`, `CircuitBreaker`, `GuardedLLM`, `make_llm`, `is_real_llm` | `api.py`, `analysis.py`, `collector.py`, сценарії кроку 9 |
| `analysis.py` | 7 | промпт, перевірка відповіді, кеш за хешем тексту | `NewsAnalysis`, `analyze_news`, `AnalysisCache`, `PROMPT_VERSION` | `api.analyze`, `jobs.run_analyze_job`, `collector.py` |
| `security.py` | 8 (9) | пароль адміна, JWT, ролі `admin` / `bot` / `user`, ліміт невдалих входів на ім'я, адміни Telegram | `AdminDep`, `BotDep`, `ReaderDep`, `load_admin_settings`, `LoginGuard`, `TokenSigner`, `decode_token` | `api.py`, `middleware.py`, `bot/client.py`, `bot/__main__.py`; `python -m news_hub.security` |
| `safe_fetch.py` | 8 | завантаження чужого URL без SSRF | `safe_fetch`, `check_url`, `FetchPolicy` | `api.py`, `collector.py`, `lead.py`, `websearch.py` |
| `webhooks.py` | 8 (9) | підпис HMAC (час + id доставки + тіло), захист від повтору, секрет Telegram | `verify_signature`, `claim_delivery`, `sign`, `verify_secret_token` | `api.scrape_webhook`, `api.telegram_webhook` |
| `notify.py` | 9 | нові новини → підписникам на слова; ранковий дайджест | `Notifier`, `notify_subscribers`, `MorningDigest` | `api.NewsFanout`, цикл розкладу |
| `collector.py` | 9 | збирач за розкладом і цикл розкладу в `lifespan` | `Collector`, `run_schedule`, `load_collect_interval` | `api.scheduled_tasks` |
| `events.py` | 9 | «одна подія — одна картка»: схожість заголовків, рейтинг «головне зараз» | `EventGrouper`, `rank`, `one_per_event` | `api.NewsFanout`, `api.top_events`, `collector.py` |
| `topics.py` | 9 | підписка на тему своїми словами: фільтр без моделі → модель лише для кандидатів | `TopicNotifier`, `topic_keywords` | `api.NewsFanout`, `api.create_topic` |
| `live.py` | 9 | WebSocket `/ws/news` через Redis pub/sub | `ConnectionManager`, `publish_news`, `listen`, `serve` | `api.lifespan`, `api.NewsFanout` |
| `assist.py` | 9 | LLM для людей: «поясни простіше», «запитай», аналіз події, підсумок дня | `explain`, `ask`, `analyze_event`, `EventAnalysis` | `api.py`, `collector.py` |
| `describe.py` | 9 | опис одним реченням і переклад заголовка — пакетом | `describe_news` | `collector.py` |
| `lead.py` | 9 | короткий опис без моделі («лід») з RSS чи сторінки статті | `make_lead`, `article_fetcher` | `models.py`, `collector.py`, `api.py` |
| `digest.py` | 9 | дайджест «головне за темами» — один для API, бота й ранкової розсилки | `Digest`, `build_digest` | `api.digest`, `notify.MorningDigest`, `bot/client.py` (тип) |
| `analytics.py` | 9 | «📊 Аналітика»: стан інформаційного поля з бази, без моделі | `Analytics`, `save_snapshots` | `api.get_analytics`, `collector.py` |
| `search.py` | 9 | пошук без регістру кирилиці, основи слів, варіанти написання | `expand`, `fold`, `llm_variants` | `api.py`, `repository.py`, `lead.py` |
| `websearch.py` | 9 | пошук у мережі (Google Новини RSS), коли в базі замало | `web_search`, `web_fetcher`, `WEB_THRESHOLD` | `api.search`, `api.ask_news` |
| `sites.py` | 9 | реєстр сайтів-джерел: домен, мова, група, стрічка | `SITES`, `ALLOWED_DOMAINS`, `site_of`, `GROUPS` | `models.py`, `collector.py`, `api.py`, бот |
| `webapp_auth.py` | 9 | перевірка `initData` Mini App (HMAC токеном бота) | `verify_init_data` | `api.webapp_auth` |
| `webapp/index.html` | 9 | сторінка Mini App | — | `GET /app` |
| `bot/settings.py` | 9 | налаштування бота з env (адміни — у `security.py`) | `BotSettings`, `load_bot_settings`, `load_webapp_url` | `api.start_bot`, `bot/__main__.py` |
| `bot/client.py` | 9 | HTTP-клієнт API з моделями відповідей | `NewsHubClient`, `UserApi`, `ApiError` | усі handlers через `InjectMiddleware` |
| `bot/factory.py` | 9 | `Bot`, `Dispatcher` з `RedisStorage`, middleware, профіль | `create_bot`, `create_dispatcher`, `setup_bot_profile` | `api.start_bot`, `bot/__main__.py`, тести |
| `bot/handlers.py` | 9 | що робити з повідомленням чи кнопкою | `build_router`, `cmd_*`, `on_*`, форми FSM | `bot/factory.py` |
| `bot/views.py` | 9 | екрани: дані з API → текст HTML + кнопки | `Screen`, `news_page`, … | `bot/handlers.py`, `notify.py` |
| `bot/keyboards.py` | 9 | дані кнопок (`CallbackData`) | `Nav`, `Card`, `Unsub`, … | `bot/handlers.py`, `bot/views.py` |
| `bot/parsing.py` | 9 | текст → дія: `/news 3`, «новини 5», «📰 Новини» — одне й те саме | `parse_input`, `news_count` | `bot/handlers.py` |
| `bot/middlewares.py` | 9 | ліміт повідомлень, «Depends для бота» (`api` від імені людини) | `RateLimitMiddleware`, `InjectMiddleware` | `bot/factory.py` |
| `bot/formatting.py` | 9 | HTML для Telegram, розбиття ≤ 4096, ключові слова | `esc`, `link`, `split_message`, `normalize_keyword`, `matches` | `bot/handlers.py`, `bot/views.py`, `notify.py`, `topics.py` |
| `bot/__main__.py` | 9 | polling: `python -m news_hub.bot` | `main` | сервіс `bot` (профіль `polling`) |

Поза `news_hub/`:

| Файл | Крок | Що це |
|---|---|---|
| `migrations/env.py`, `migrations/versions/0001…0010` | 3, 7, 8, 9 | Alembic; адреса бази — з `news_hub.db.DATABASE_URL` ([Модель даних](data_model.md#migrations)) |
| `Dockerfile`, `.dockerignore` | 10 (12) | образ: залежності окремим шаром — з `requirements.lock` з `--require-hashes`, користувач `app`, `HEALTHCHECK`, CMD в exec-формі |
| `requirements.txt`, `requirements.lock`, `requirements-dev.txt` | 1 → 12 | діапазони `>=`, які проєкт підтримує; точні версії з sha256 для образу (69 записів, крок 12); інструменти тестів і `fastapi[standard]` для `fastapi dev` |
| `pyproject.toml` | 1 | `[tool.fastapi] entrypoint = "news_hub.api:app"` — звідки `fastapi dev` бере застосунок |
| `docker-compose.yml`, `docker-compose.dev.yml`, `nginx/nginx.conf` | 3 → 11 | файл Compose з'явився в кроці 3 (лише база); уся система — з кроку 11 |
| `scripts/backup.sh`, `scripts/restore.sh` | 11 | `pg_dump` з контейнера і відновлення |
| `scripts/make_env.py`, `scripts/smoke.sh` | 12 | `.env` з випадковими секретами; smoke-тест стеку через nginx (12 перевірок, зокрема WebSocket і Mini App) |
| `.gitleaks.toml` (корінь репозиторію) | 12 | правила gitleaks за замовчуванням + винятки для навчальних значень |
| `tests/` | 3 → 12 | [Тести FastAPI проєкту: що перевіряють, а що пропускають](test_map.md) |
| `CLAUDE.md`, `.claude/` | 6 | правила для AI-асистента, дозволи, hook `pytest -m unit`, skill `/add-news-source` |

## Конфігурація { #config }

Уся конфігурація — змінні середовища; файлів налаштувань у коді немає. Важливіше за перелік — **що буде без
змінної**: деякі вмикають частину застосунку (без них — `503` чи «вимкнено»), деякі з поганим значенням не дають
застосунку стартувати.

??? question "Подумай: адмін забув задати `WEBHOOK_SECRET`. А інший адмін задав `JWT_SECRET=secret` (шість символів). Чи мають ці дві помилки закінчуватися однаково?"
    Ні. Перша — «частину не налаштовано»: зовнішнього планувальника немає, і це нормально. Застосунок працює,
    а `POST /api/webhooks/scrape` чесно відповідає `503 webhook вимкнено`.

    Друга — «налаштовано, але погано»: шість символів секрету JWT підбираються перебором. Працювати з таким
    секретом гірше, ніж не працювати зовсім: кожен виданий токен можна підробити. Тому `load_admin_settings`
    кидає `RuntimeError` при старті, і в журналі одразу `Application startup failed`, а не дірка, яку помітять
    через місяць.

| Змінна | Де читається | За замовчуванням | Немає | Погане значення |
|---|---|---|---|---|
| `DATABASE_URL` | `db.py:21` (під час імпорту) | `sqlite+aiosqlite:///news_hub.db`; в образі — `sqlite+aiosqlite:////data/news_hub.db` (`Dockerfile`) | SQLite-файл | помилка з'єднання → `/health/ready` = 503 |
| `REDIS_URL` | `cache.py:30` | `redis://localhost:6379/0`; `fakeredis://` — у пам'яті | — | `/health/ready` = 503, стрічка — 500 ([Модель даних](data_model.md#redis-down)) |
| `JWT_SECRET`, `ADMIN_PASSWORD_HASH` | `security.py:79` `load_admin_settings` (`lifespan`) | — | обидві порожні → запис, бот і дії з моделлю — `503` | секрет < 32 символів чи не bcrypt-хеш → `RuntimeError`, старт зупиняється |
| `ADMIN_USERNAME`, `JWT_EXPIRE_MINUTES` | там само | `admin`, `30` | — | — |
| `BOT_ADMIN_IDS` | там само (`parse_telegram_ids`) | порожньо | адмін-дій у боті — нікому | не числа через кому → `RuntimeError`; задано без `JWT_SECRET` і хешу → `RuntimeError` |
| `LOGIN_FAIL_LIMIT`, `LOGIN_FAIL_WINDOW` | `security.py:58` (імпорт) | `20`, `900` | — | не число → помилка імпорту |
| `WEBHOOK_SECRET` | `webhooks.py:47` (`lifespan`) | — | `POST /api/webhooks/scrape` → `503` | < 32 символів → `RuntimeError` |
| `LLM_PROVIDER` | `llm.py:404` `make_llm` (`lifespan`) | `gemini` | — | не `gemini` / `claude` / `anthropic` / `fake` → `ValueError`, старт зупиняється |
| `GEMINI_API_KEY`, `GEMINI_MODELS` | там само | пул `MODEL_POOL` | `make_llm()` → `None`: аналіз → `503`, «простіше», питання й дайджест → `analysis: false` з поясненням | — |
| `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_EFFORT` | там само (`LLM_PROVIDER=claude`) | `claude-haiku-5-5` | `None`, як вище | `CLAUDE_EFFORT` не з дозволених → `ValueError` |
| `ANTHROPIC_MODEL` | там само (`LLM_PROVIDER=anthropic`, як у кроці 7) | — | `None` | — |
| `LLM_TIMEOUT`, `LLM_MAX_TOKENS` | `llm.py:50` (імпорт) | `30`, `2048` | — | не число → помилка імпорту |
| `RATE_LIMIT_REQUESTS`, `RATE_LIMIT_WINDOW` | `middleware.py:51` (імпорт) | `5`, `60` | — | не число → помилка імпорту |
| `ANALYZE_RATE_LIMIT`, `WEB_RATE_LIMIT` | `middleware.py:53`, `:57` | `10`, `10` | — | те саме |
| `LOGIN_RATE_LIMIT`, `LOGIN_RATE_WINDOW` | `middleware.py:54` | `5`, `300` | — | те саме |
| `BOT_TOKEN` | `bot/settings.py:31` `load_bot_settings` (`lifespan`) | — | бота, розсилки й ранкового дайджесту немає, API працює як раніше | неправильний токен → у журналі `401`, API працює |
| `TELEGRAM_WEBHOOK_URL`, `TELEGRAM_WEBHOOK_SECRET` | там само | — | бот лише через polling, `POST /api/telegram/webhook` → `503` | URL не `https://` (без `TELEGRAM_API_URL`) чи секрет не 32–256 символів `A-Z a-z 0-9 _ -` → `RuntimeError` |
| `TELEGRAM_API_URL` | там само | api.telegram.org | — | — |
| `API_URL` | там само (лише polling) | `http://127.0.0.1:8000`; у Compose — `http://api:8000` | — | — |
| `WEBAPP_URL` | `bot/settings.py:24` `load_webapp_url` | — | кнопки Mini App немає | не `https://` → `RuntimeError` |
| `SCRAPE_INTERVAL_MINUTES` | `collector.py:77` (`lifespan`) | вимкнено (у Compose `0`) | збирача немає | не ціле число чи менше 5 → `RuntimeError` |
| `FOREIGN_FEEDS` | `collector.py:89` | `on` | — | не `on` / `off` → `RuntimeError` |
| `WEB_SEARCH` | `api.py:221` | `on` | — | `0` / `false` / `no` / `off` → пошук лише в базі |
| `LIVE_ALLOWED_ORIGINS`, `LIVE_MAX_CONNECTIONS` | `live.py:36`, `:33` | свій хост; `200` | браузер з чужого сайту не підключиться до `/ws/news` | — |
| `DOCS_ENABLED` | `api.py:227` (імпорт) | `true`; у Compose — `${DOCS_ENABLED:-false}` | — | `0` / `false` / `no` / `off` → `/docs`, `/redoc`, `/openapi.json` віддають `404` |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `docker-compose.yml` | `news_hub`, `news`, — | `POSTGRES_PASSWORD` — `:?`, Compose не стартує | — |
| `HTTP_PORT` | `docker-compose.yml` | `80` | — | — |
| `FORWARDED_ALLOW_IPS` | uvicorn (задано в `docker-compose.yml`) | `${NGINX_IP:-172.28.0.10}` — адреса nginx | — | — |
| `EDGE_SUBNET`, `NGINX_IP` | `docker-compose.yml` (мережа `edge`, `ipv4_address` nginx, `FORWARDED_ALLOW_IPS`) | `172.28.0.0/24`, `172.28.0.10` | — | підмережа зайнята → `Pool overlaps with other one on this address space`; задавати обидві разом |

Дві стратегії — і обидві навмисні:

- **Необов'язкова частина вимкнена — решта працює.** Немає ключа LLM, токена бота, секрету webhook — застосунок
  стартує, а відповідний ендпоінт чесно каже `503` з поясненням (або `analysis: false`, як `/api/features`). Так
  Compose не падає «по колу» через сервіс, який сьогодні не потрібен ([крок 11](../tutorials/11_compose_deploy/external_services.md)).
- **Задано, але погано — не стартуємо взагалі (fail-fast).** Короткий `JWT_SECRET` чи обрізаний хеш пароля
  (типова помилка `.env` без лапок, крок 11) — це не «вимкнено», а дірка або 500 на кожному вході. Краще
  `Application startup failed` у журналі одразу, ніж здогадуватись потім.

Деталі кожної перевірки — [Патерни в коді → Fail-fast](patterns.md#fail-fast).

## Правила архітектури і хто їх стереже { #rules }

`CLAUDE.md` кроку 12 перелічує правила проєкту. Правило, яке ніхто не перевіряє, з часом стає побажанням.
Тому частину з них перевіряє не людина, а тест або CI:

| Правило | Хто перевіряє |
|---|---|
| новий ендпоінт запису — з `dependencies=[AdminDep]`; публічні перелічено в `PUBLIC` | `tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin` — обходить усі маршрути і шукає `require_admin`, `require_bot` чи `require_reader` у дереві залежностей |
| будь-яке джерело повертає `list[RawNews]`, перевіряє лише `NewsItem` | `tests/unit/test_pipeline.py`, `tests/unit/test_pravda.py::test_pipeline_rss_to_model` |
| домени — точний збіг або піддомен, ніколи `endswith(d)` | `tests/unit/test_models.py`, `tests/unit/test_pravda.py::test_allowed_hosts` |
| тести не ходять у мережу | `FakeLLM`, двійник Telegram, HTML- і RSS-фікстури (`tests/fixtures/feeds/`); `tests/unit/test_pravda.py::test_parser_does_not_touch_network` |
| чужі URL — лише через `safe_fetch` | `tests/integration/test_sources_ssrf.py`, `tests/unit/test_safe_fetch.py` |
| усе ззовні в HTML бота — через `esc` / `link` | двійник Telegram відхиляє невалідний HTML, як справжній: `tests/unit/test_bot_formatting.py`, `tests/integration/test_bot.py` |
| нижні межі в `requirements.txt` — справжні | job `min-versions` у CI (`uv --resolution lowest-direct`) |
| образ ставить точні версії з хешами; `requirements.lock` відповідає `requirements.txt`; у залежностях немає відомих вразливостей; в історії git немає секретів | `Dockerfile` (`pip install --require-hashes -r requirements.lock`) і job `supply-chain` у CI ([Що перевіряють тести → CI](test_map.md#ci)) |
| кожна відповідь — із заголовками безпеки | `tests/integration/test_admin_api.py::test_security_headers_on_every_answer`; через nginx — `scripts/smoke.sh` |
| в образі немає dev-залежностей, `.env`, тестів | `tests/docker/test_image.py` |
| моделі збігаються з міграціями | `alembic check` у job `postgres` |

Решту правил (бот без власного SQL, `PROMPT_VERSION` після зміни промпту, коментарі українською, `logging` замість
`print`) тримає рев'ю. Як писати код, щоб ці перевірки лишались зеленими, і як перетворити правило «бот — лише
клієнт API» на тест — [Як додати ендпоінт, міграцію чи кнопку бота у FastAPI](extending.md).

## Довідка { #reference }

| Питання | Відповідь |
|---|---|
| скільки процесів | 5 сервісів + 2 у профілях; `migrate` завершується після міграцій |
| де фонова робота | у процесі `api`: `BackgroundTasks`, `NewsFanout`, `register_bot`, `live.listen`, `run_schedule` |
| бот і база | бот — клієнт API (`NewsHubClient`); webhook — `ASGITransport(app)`, polling — HTTP до `API_URL` |
| чому `app.state` | ресурс ділять ендпоінти, middleware, фонові задачі й розклад — `Depends` є лише в ендпоінтах |
| граф імпортів | `python examples/deep_dive/imports.py steps/12_ci_cd` |
| не налаштовано / налаштовано погано | `503` чи «вимкнено» / `RuntimeError` при старті |

## Що далі { #next }

[FastAPI request lifecycle: шлях запиту до бази й назад](request_lifecycle.md) — той самий застосунок, але в русі: один запит від nginx до
відповіді, з журналом запуску.

**Офіційна документація:** [Bigger Applications](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter` і кілька файлів; [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — старт і зупинка застосунку; [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`.
