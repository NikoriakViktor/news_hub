# News Hub Deep Dive

> Розібрано версію [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd). [Крок 13](../tutorials/13_streams/index.md) додає до неї лише потоки.
> Як ми до неї дійшли — [Zero to Hero](../tutorials/README.md), кроки 0–12. Теорія — частини I–X книги.

> **Що ти винесеш з цього розділу.** Ти побачиш News Hub не як дванадцять окремих кроків, а як одну систему:
> які процеси працюють, що відбувається з одним запитом від nginx до бази, що лежить у таблицях і в Redis, як
> називаються рішення, які ми приймали по дорозі, і що перевіряє кожен з 617 тестів. А головне — ти знатимеш,
> куди дописати новий код, щоб нічого не зламати.

## Навіщо цей розділ { #why }

Уяви, що ти пройшов усі дванадцять кроків. Ти пам'ятаєш, **як** з'являлося кожне рішення: у кроці 4 додали кеш,
бо стрічку читали частіше, ніж писали; у кроці 8 закрили запис токеном, бо будь-хто міг стерти базу; у кроці 9
бот став клієнтом API. Це історія — і вона добре пояснює, **чому** код такий.

Тепер приходить задача: «Підписники скаржаться, що сповіщення приходять із запізненням. Розберись». Історія
тут допомагає мало. Потрібно інше: де саме живе розсилка, хто її запускає, у якому процесі, після якої транзакції,
через який Redis-ключ проходить. Тобто потрібна **карта**.

??? question "Подумай: ти щойно переїхав у нове місто і знаєш дорогу від дому до роботи. Чи досить цього, щоб знайти аптеку, коли вона потрібна терміново?"
    Ні. Ти знаєш **один маршрут** — послідовність поворотів, яку пройшов багато разів. Але аптека може бути за два
    квартали вбік, і маршрут про неї нічого не каже. Щоб знайти її, потрібна **мапа**: усі вулиці одразу, без
    порядку, у якому ти їх відкривав.

    З кодом те саме. Кроки книги — маршрут: зміна за зміною, у тому порядку, у якому вони з'являлися. Deep Dive —
    мапа: та сама фінальна версія, але розкладена так, щоб знайти будь-яке місце, не проходячи всю дорогу знову.

Deep Dive — та сама фінальна версія, але розібрана **як ціле**:

| Zero to Hero (маршрут) | Deep Dive (мапа) |
|---|---|
| «що змінилось у кроці N» | «як воно влаштоване зараз» |
| порядок — за часом появи | порядок — від процесів до рядка коду |
| один модуль за раз | усі модулі разом: хто кого викликає |
| `git diff` між кроками | `файл:рядок` у фінальному коді |

Для кого: ти пройшов кроки й хочеш побачити систему цілком — або прийшов одразу до готового застосунку і хочеш
його розширити. Теорію тут не повторюємо, а посилаємось на кроки й частини книги, де вона пояснена повністю.

## Що в News Hub зараз { #inventory }

Перш ніж читати карту, корисно знати її масштаб. Перше правило Deep Dive: **числа беруться з коду, а не з
пам'яті**. Кожне число нижче отримане командою, яку можна повторити.

??? question "Подумай: навіщо так вимагливо? Хіба не можна написати «близько 40 модулів» і «кілька сотень тестів»?"
    Бо застосунок росте, а текст — ні. Попередня версія цього розділу рахувала 26 модулів і 372 тести. Відтоді крок 9
    виріс (бот став клієнтом API, з'явилися події, Mini App, аналітика, збирач за розкладом) — і модулів стало 43, а
    тестів — 617. Число «з пам'яті» застаріває мовчки, і читач починає сумніватися в усьому тексті.

    Число з командою поруч перевіряється за секунду. Якщо команда дала інше — текст застарів, і це видно одразу.

| Що | Скільки | Звідки число |
|---|---|---|
| модулів Python у `news_hub/` | 43: 32 у корені пакета й 11 у `bot/` | `mypy --strict news_hub` → `Success: no issues found in 43 source files` |
| HTTP-ендпоінтів | 48 + WebSocket `/ws/news`; в OpenAPI — 47 (`GET /` лише перенаправляє на `/app`) | `app.routes` |
| хто має доступ | 21 без токена, 13 лише адміну, 8 лише боту, 6 «читачеві» (адмін, бот від імені людини чи людина з Mini App) | залежності `require_admin`, `require_bot`, `require_reader`; список `PUBLIC` у `tests/integration/test_admin_api.py` |
| таблиць / міграцій | 6 (`news`, `sources`, `subscriptions`, `chat_settings`, `topics`, `analytics_days`) / 10 (`0001`…`0010`) | `alembic history` |
| сервісів Compose | 5 + 2 у профілях (`bot` — профіль `polling`, `twin`) | `docker-compose.yml` |
| тестів | 617: 609 за замовчуванням (321 unit + 288 integration) + 6 `docker` + 2 `llm` | `pytest --collect-only -m ""`; `pytest -q` → `609 passed, 8 deselected` |
| jobs CI | 7 (`tests` — матриця з двох версій Python) | `.github/workflows/news_hub.yml` |

## Карта системи { #map }

Почнімо з найвищої точки: хто з ким розмовляє. Без коду, лише ролі.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    U["клієнт<br>curl · Swagger · Mini App"] --> NG["nginx<br>:80"]
    TG["Telegram<br>webhook"] --> NG
    NG --> API["api<br>FastAPI · uvicorn"]
    API --> PG[("PostgreSQL<br>6 таблиць")]
    API --> RD[("Redis<br>кеш · ліміти · задачі · FSM")]
    API --> SRC["сайти новин<br>rbc.ua · RSS"]
    API --> LLM["LLM<br>Gemini · Claude"]
    API --> TG2["Telegram Bot API<br>відповіді й розсилка"]
    MIG["migrate<br>alembic upgrade head"] --> PG

    class U,TG,TG2,SRC step
    class NG,API decision
    class PG,RD success
    class LLM,MIG warning
```

Прочитай стрілки як речення: «клієнт іде до nginx», «nginx передає запит API», «API пише в PostgreSQL». Помітно,
що майже всі стрілки виходять з одного прямокутника — `api`. Це не випадковість, а головне архітектурне
рішення фінальної версії.

??? question "Подумай: де на цій карті Telegram-бот? Окремого прямокутника для нього немає."
    Бот живе **всередині** `api` (у режимі webhook) або окремим процесом без бази (у режимі polling). В обох
    випадках він — **клієнт HTTP API**: кожна його кнопка — запит до тих самих ендпоінтів, якими користуються
    Swagger і Mini App. Своєї бази, свого SQL і своїх правил у бота немає.

    Тому на карті його немає окремо: з погляду даних бот — ще один «клієнт», як `curl`. Як саме бот ходить в API,
    не виходячи з процесу, — на сторінці [Архітектура](architecture.md#bot-client).

Звідки береться кожна стрілка і які це процеси насправді — сторінка [Архітектура](architecture.md).

## Сторінки розділу { #pages }

| Сторінка | На яке питання відповідає |
|---|---|
| [Архітектура](architecture.md) | які процеси працюють, що живе всередині `api` (фонові задачі, бот, розклад, WebSocket), які шари в коді й хто кого імпортує (граф, отриманий з коду), **карта модулів** і змінні середовища |
| [Життєвий цикл запиту](request_lifecycle.md) | що відбувається з одним запитом від nginx до відповіді: middleware, rate limit, `Depends`, сесія, кеш, SQL, фонові задачі, коди помилок — з журналом запуску |
| [Модель даних і Redis](data_model.md) | таблиці й стовпці, міграції `0001`–`0010`, індекси, SQLite проти PostgreSQL, усі ключі Redis з TTL, що буде, коли Redis упав |
| [Каталог патернів](patterns.md) | Repository, Unit of Work, DI, Strategy, Adapter, Decorator, Circuit breaker, Cache-aside, Fail-fast, Pub/Sub… — де кожен у коді, навіщо і з якого кроку |
| [Карта тестів](test_map.md) | які тести є, що в них справжнє, а що підмінене, що ловить кожен файл, **CI** — які jobs що запускають |
| [Як розширювати](extending.md) | нове джерело новин, ендпоінт, дія бота, міграція, змінна середовища — які файли й тести зачепити |

Порядок читання — згори донизу: кожна сторінка спирається на попередню. Якщо прийшов з конкретною задачею
(«додати ендпоінт»), іди одразу на [Як розширювати](extending.md): звідти посилання ведуть назад на потрібні місця.

## Запустити фінальну версію локально { #run }

Карту найкраще читати, коли застосунок працює поруч і кожне твердження можна перевірити. Без Docker,
PostgreSQL, Redis і ключа LLM:

```bash
cd steps/12_ci_cd
pip install -r requirements-dev.txt
python -m news_hub.security                # пароль → рядки ADMIN_PASSWORD_HASH='…' і JWT_SECRET='…'
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'
export REDIS_URL=fakeredis:// LLM_PROVIDER=fake
alembic upgrade head                       # файл news_hub.db, міграції 0001 → 0010
fastapi dev                                # http://127.0.0.1:8000/docs
```

`fastapi dev` бере застосунок з `pyproject.toml` (`[tool.fastapi] entrypoint = "news_hub.api:app"`). `/docs`
локально є, бо `DOCS_ENABLED` за замовчуванням `true`; у Compose — `false`, і `/docs`, `/redoc`, `/openapi.json`
відповідають `404`. Запуск з `DOCS_ENABLED=false`:

```text
12:40:26 INFO news_hub: 8a9e317a GET /docs → 404 0.6 ms
12:40:26 INFO news_hub: c79a6e81 GET /redoc → 404 0.4 ms
12:40:26 INFO news_hub: 53b7c44e GET /openapi.json → 404 0.4 ms
```

Чому саме так — [Архітектура → конфігурація](architecture.md#config).

??? question "Подумай: а що буде, якщо пропустити рядок з `ADMIN_PASSWORD_HASH` і `JWT_SECRET`? Застосунок не стартує?"
    Стартує — і читання працює. Але все, що потребує токена (запис, бот, дії з моделлю), чесно відповідає `503`.
    Запуск без цих двох змінних:

    ```text
    12:40:22 INFO news_hub: eccb3e8e GET /health/ready → 200 18.5 ms
    12:40:22 INFO news_hub: 3a3c49f3 POST /api/scrape → 503 4.3 ms
    12:40:22 INFO news_hub: 06969e70 GET /api/subscriptions/1 → 503 3.0 ms
    12:40:22 INFO news_hub: b8d322d1 POST /api/news/1/explain → 503 4.1 ms
    ```

    ```json
    {"detail":"адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH"}
    ```

    Це навмисно: «не налаштовано» — нормальний стан (частина вимкнена), а «налаштовано погано» — помилка при
    старті. Обидві стратегії розібрано в [Каталог патернів → Fail-fast](patterns.md#fail-fast).

Журнали на сторінках цього розділу зняті скриптом
[`examples/deep_dive/trace_run.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/trace_run.py):
SQLite-файл, `LLM_PROVIDER=fake`, `WEB_SEARCH=off`, але Redis — справжній (`redis:7-alpine` у контейнері), щоб
показати ключі й TTL. З `fakeredis://` застосунок відповідає так само, лише ключі живуть у пам'яті процесу.

Уся система в Compose — [крок 11](../tutorials/11_compose_deploy/index.md), той самий шлях у CI —
[крок 12](../tutorials/12_ci_cd/index.md).

## Довідка { #reference }

| Що | Де |
|---|---|
| фінальний код | `steps/12_ci_cd` |
| усе одним запуском | `python ../../examples/deep_dive/trace_run.py` з `steps/12_ci_cd` (потрібен Redis на `127.0.0.1:6391`) |
| граф імпортів | `python examples/deep_dive/imports.py steps/12_ci_cd` |
| які тести імпортують модуль | `python examples/deep_dive/test_imports.py steps/12_ci_cd` |
| Redis недоступний | `python ../../examples/deep_dive/redis_down.py` з `steps/12_ci_cd` |
| перевірки перед комітом | `pytest -m unit`, `pytest`, `mypy --strict news_hub`; Compose — `scripts/smoke.sh` |

**Офіційна документація:** [Bigger Applications](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter` і кілька файлів.
