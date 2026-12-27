---
title: "PostgreSQL і Redis разом: що де зберігати, приклад"
description: "Що зберігати в PostgreSQL, а що в Redis на прикладі проєкту FastAPI: шість таблиць, ключі Redis з TTL, міграції, індекси, SQLite і збій Redis."
---

# PostgreSQL і Redis разом: що де зберігати, приклад

**Коротко.** У PostgreSQL тримай те, що не можна загубити: новини, підписки, підсумки. У Redis – те, що можна відновити або що саме застаріває: кеш, лічильники, статуси задач. Майже кожен ключ Redis повинен мати строк життя, а його назва – показувати, що в ньому лежить, наприклад `rate:login:<адреса>`.

> News Hub Deep Dive · сторінка 3 з 6. Код: [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/tables.py),
> [`news_hub/repository.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/repository.py),
> [`migrations/versions/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/migrations/versions),
> [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/cache.py).
> Теорія: [Частина V. Бази даних](../05_databases/README.md), [крок 3](../tutorials/03_sqlalchemy_alembic/index.md),
> [Redis](../06_middleware_cache_jobs/redis_basics.md).

> **Що ти винесеш з цієї сторінки.** Ти знатимеш усе, що News Hub зберігає: шість таблиць у базі й понад двадцять
> видів ключів у Redis. Для кожного — хто пише, хто читає, скільки живе і з якого кроку з'явилось. А ще — як
> розвивалась схема (десять міграцій), де SQLite і PostgreSQL поводяться по-різному і що станеться, коли Redis
> зникне.

## Задача { #task }

Пізній вечір. Дмитрові приходить сповіщення: «диск бази заповнено на 85 %». Йому треба швидко
відповісти на три питання: що росте (новини? підписки? підсумки аналітики?), що можна почистити без втрат і що
зламається, якщо тимчасово перезапустити Redis, щоб звільнити пам'ять.

??? question "Подумай: Redis і PostgreSQL обидва «зберігають дані». Чим вони різні для Дмитра, коли він вирішує, що можна видалити?"
    PostgreSQL — **пам'ять, яку не можна загубити**: новина, підписка людини, підсумок аналітики за минулий
    тиждень. Звідти без резервної копії нічого не видаляють.

    Redis у News Hub — **пам'ять, яку можна відновити** (майже вся): кеш стрічки перебудується з бази за один
    запит, кеш аналізу — новим викликом моделі (дорожче, але можливо), лічильник ліміту просто почнеться з нуля.
    Майже кожен ключ має TTL — він сам себе видалить.

    Тож порядок думок Дмитра: спершу знайти, що росте в базі, і лише потім — що в Redis можна втратити. Ця
    сторінка — саме такий опис: таблиця за таблицею, ключ за ключем.

## Таблиці { #tables }

Уяви бібліотеку. Є головний каталог книжок (`news`), список постачальників (`sources`), картки читачів з
улюбленими темами (`subscriptions`, `topics`), розклад розсилки (`chat_settings`) і щоденник — «що читали
цього дня» (`analytics_days`). Каталоги між собою не зшиті нитками: картка читача не вказує на конкретну
книжку, вона лише каже «мене цікавить бюджет».

```mermaid
erDiagram
    news {
        int id PK
        string url UK "500, унікальний"
        string title "300"
        string source "100, індекс"
        string lang "2, індекс"
        string category "100, індекс"
        time published_time "NULL"
        datetime scraped_at "now()"
        string summary "300, NULL"
        string ai_category "30, NULL, індекс"
        string sentiment "10, NULL, індекс"
        json keywords "NULL"
        datetime analyzed_at "NULL"
        int event_id "NULL, індекс"
        string original_title "300, NULL"
        text search_text "порожній рядок"
        string lead "300, NULL"
        string brief "200, NULL"
    }
    sources {
        int id PK
        string url UK "500, унікальний"
        string name "100"
        datetime created_at "now()"
    }
    subscriptions {
        int id PK
        bigint chat_id "індекс"
        string keyword "40"
        datetime created_at "now()"
    }
    topics {
        int id PK
        bigint chat_id "індекс"
        string text "200"
        json keywords
        datetime created_at "now()"
    }
    chat_settings {
        bigint chat_id PK
        bool digest_enabled "індекс"
        smallint digest_hour "0–23, Київ"
        date last_digest_on "NULL"
        datetime updated_at "now()"
    }
    analytics_days {
        date day PK
        json stats "analytics.DayStats"
        datetime created_at "now()"
    }
    alembic_version {
        string version_num PK "0010"
    }
```

Зовнішніх ключів між таблицями **немає**, і це не недогляд.

??? question "Подумай: підписка на слово «бюджет» — це ж зв'язок «чат ↔ новини». Чому в `subscriptions` немає стовпця `news_id`?"
    Бо підписка — це **правило**, а не зв'язок з конкретною новиною. Новини, що збігаються зі словом, з'являться
    завтра, післязавтра, через місяць — і жодної з них ще немає в базі, коли людина підписується. Збіг «слово ↔
    заголовок» рахується в Python (`bot/formatting.py:60` `matches`) щоразу після збору, для нових новин, і не
    зберігається.

    Так само з іншими таблицями:

    - `sources` — лише адреси RSS, які додав адмін. Новина з RSS не пам'ятає, з якого джерела прийшла:
      `news.source` — домен з URL (`rbc.ua`, `pravda.com.ua`);
    - `news.event_id` — id іншої новини тієї самої таблиці (першої новини події), а не зовнішній ключ: новину-«голову»
      можуть видалити, і тоді подія просто розпадеться, без каскадів.

| Таблиця | Модель | Міграція | Крок | Хто пише | Хто читає |
|---|---|---|---|---|---|
| `news` | `NewsRow` (`tables.py:26`) | `0001`, `0002`, `0007`–`0009` | 3, 7, 9 | `NewsRepository.insert_new` (збір: API, фонова задача, RSS, збирач), `create`, `PATCH`, `save_analysis`, `set_event`, `fill_leads`, `delete`, `clear` | `find`, `search`, `stats`, `count`, `latest`, `find_events`, `event_members`, `find_unanalyzed` |
| `sources` | `SourceRow` (`tables.py:63`) | `0003` | 8 | `SourceRepository.create`, `delete` | `all`, `get` → `POST /api/sources/{id}/fetch`, збирач |
| `subscriptions` | `SubscriptionRow` (`tables.py:76`) | `0004` | 9 | `SubscriptionRepository.subscribe`, `unsubscribe`, `remove_chat` (чат заблокував бота) | `list_for_chat`, `by_chat` (розсилка) |
| `chat_settings` | `ChatSettingsRow` (`tables.py:94`) | `0005` | 9 | `ChatSettingsRepository.save`, `disable`; `claim_due` позначає «сьогодні надіслано» | `claim_due` (ранковий дайджест) |
| `topics` | `TopicRow` (`tables.py:108`) | `0006` | 9 | `TopicRepository.create`, `remove`, `remove_chat` | `list_for_chat`, `all` (розсилка за темами) |
| `analytics_days` | `AnalyticsDayRow` (`tables.py:127`) | `0010` | 9 | `analytics.save_snapshots` (збирач, раз на день) | `GET /api/analytics` — лінії трендів за 7–14 днів |

Що росте в Дмитра? Майже напевно `news`: збирач за розкладом додає новини кожні `SCRAPE_INTERVAL_MINUTES`.
`analytics_days` — рядок на день, `chat_settings` — рядок на чат. Саме тому з'явилась `analytics_days`
(міграція `0010`, крок 9): підсумки дня мають жити, навіть коли старі новини почистять.

### Стовпці `news` { #news-columns }

| Стовпець | Тип | NULL | Звідки значення |
|---|---|---|---|
| `id` | `INTEGER` PK | ні | база; росте разом із часом збору — тому `latest` сортує за `id DESC` |
| `url` | `VARCHAR(500)`, `UNIQUE` | ні | `NewsItem.url`; унікальність — опора `ON CONFLICT (url) DO NOTHING` і `409` |
| `title` | `VARCHAR(300)` | ні | `NewsItem.title`, 10–300 символів; для світових стрічок — переклад |
| `source` | `VARCHAR(100)`, індекс | ні | домен з URL без `www.` |
| `lang` | `VARCHAR(2)`, індекс | ні | мова з реєстру сайтів (`sites.py`); для rbc.ua — `/ukr/` → `uk`, `/rus/` → `ru` |
| `category` | `VARCHAR(100)`, індекс | ні | розділ у шляху URL (`CATEGORIES`, `models.py:28`) або з RSS `<category>`; змінює `PATCH` |
| `published_time` | `TIME` | так | «HH:MM» зі стрічки або час з ISO `<time datetime>` |
| `scraped_at` | `DATETIME(timezone=True)`, `server_default now()` | ні | база в момент INSERT |
| `summary`, `ai_category`, `sentiment`, `keywords`, `analyzed_at` | `VARCHAR(300)`, `VARCHAR(30)` індекс, `VARCHAR(10)` індекс, `JSON`, `DATETIME(tz)` | так | `save_analysis` (`repository.py:231`); `NULL` — ще не аналізували |
| `event_id` | `INTEGER`, індекс | так | `EventGrouper` після збору (`set_event`); `NULL` — новина сама собі подія |
| `original_title` | `VARCHAR(300)` | так | заголовок мовою оригіналу для світових стрічок (`describe.py`) |
| `search_text` | `TEXT`, `server_default ''` | ні | `search_text_of` (`search.py:64`): заголовок, оригінал, підсумок, ключові слова, лід, опис — знижені `casefold()` |
| `lead` | `VARCHAR(300)` | так | опис зі стрічки сайту чи сторінки статті, без моделі (`lead.py`) |
| `brief` | `VARCHAR(200)` | так | одне речення від моделі (`describe.py`) |

Аналіз LLM лежить у тому самому рядку, а не в окремій таблиці: одна новина — один аналіз, повторний аналіз
(`?force=true`) перезаписує попередній. Окрема таблиця знадобилась би для історії аналізів чи кількох моделей
на одну новину — зараз цього немає.

??? question "Подумай: `search_text` — це копія того, що вже є в `title`, `summary`, `keywords`. Дублювати дані погано. Навіщо цей стовпець?"
    Бо SQLite не вміє знижувати регістр кирилиці: вбудований `lower('НБУ')` повертає `'НБУ'`. Пошук «нбу» не
    знаходив «НБУ». Перша спроба (крок 3) — підмінити `lower()` у SQLite Python-функцією (`db.py:32`
    `_unicode_lower`). Це працювало, але `lower(title) LIKE '%нбу%'` по кількох стовпцях щоразу переписувало б
    рядок у пам'яті для кожної новини.

    Рішення кроку 9 — порахувати «текст для пошуку» **один раз під час запису**, у Python, де `casefold()` знає
    будь-яку абетку, і шукати `search_text LIKE '%нбу%'` без жодного `lower()` — однаково в SQLite і PostgreSQL.
    Ціна дублювання — обов'язок оновлювати стовпець після кожної зміни: тому `refresh_search_text(row)`
    викликають `PATCH` (`api.py:984`), `save_analysis` і `fill_leads`. `_unicode_lower` у `db.py` лишився, але
    запити репозиторію на нього вже не спираються.

### Одна новина — шість форм { #news-forms }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    RAW["RawNews<br>TypedDict, лише рядки"] --> V{"NewsItem<br>Pydantic"}
    V -->|"ні"| REJ["Rejected<br>raw + errors"]
    V -->|"так"| VAL["news_values()<br>dict стовпців"]
    VAL --> ROW["NewsRow<br>рядок таблиці"]
    ROW --> OUT["NewsOut<br>відповідь API"]
    ROW --> NEW["NewNews<br>для розсилки"]

    class RAW,VAL,NEW step
    class V decision
    class ROW,OUT success
    class REJ error
```

| Форма | Де | Навіщо окремо |
|---|---|---|
| `RawNews` | `parser.py:31` | так дані дає HTML чи RSS: рядки, ще не перевірені; будь-яке джерело повертає саме його |
| `NewsItem` | `models.py:83` | перевірена новина: або вона правильна, або її немає (`ValidationError` → `Rejected`, `models.py:157`) |
| `news_values()` | `repository.py:72` | словник стовпців для `INSERT` — і `search_text` уже порахований |
| `NewsRow` | `tables.py:26` | рядок таблиці: `id`, час збору, аналіз, подія — того, чого в HTML немає |
| `NewsOut` | `api.py:453` | `NewsItem` + поля бази; `from_attributes=True` — будується прямо з `NewsRow` |
| `NewNews` | `repository.py:60` | лише те, що потрібно розсилці й WebSocket: результат `RETURNING id, title, url, lang, source, lead, brief` |

Чому моделей кілька, а не одна на все, — [крок 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md).

## Міграції { #migrations }

Схема бази — не фото, а історія. Кожен крок, якому знадобився новий стовпець чи таблиця, дописав у цю
історію сторінку — міграцію. База на сервері пам'ятає, яку сторінку прочитала останньою (`alembic_version`), і
`alembic upgrade head` дочитує решту.

```text
$ alembic history
0009 -> 0010 (head), analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
<base> -> 0001, news table — таблиця новин агрегатора (крок 3)
```

| Міграція | Що робить | Ручні правки й рішення |
|---|---|---|
| `0001_news_table.py` | таблиця `news` (8 стовпців), `UNIQUE (url)`, індекси `ix_news_category`, `ix_news_lang`, `ix_news_source` | `server_default=sa.text('now()')` (лише PostgreSQL) → `sa.func.now()` — кожна база отримує свій SQL |
| `0002_llm_analysis.py` | 5 стовпців аналізу, усі `nullable=True`; індекси `ix_news_ai_category`, `ix_news_sentiment` | наявні рядки не переписуються: лишаються з `NULL`; `batch_alter_table` — для SQLite |
| `0003_sources_table.py` | таблиця `sources`, `UNIQUE (url)` | `server_default` → `sa.func.now()` |
| `0004_subscriptions_table.py` | таблиця `subscriptions`, `UNIQUE (chat_id, keyword)` з іменем `uq_subscription_chat_keyword`, індекс `ix_subscriptions_chat_id` | `chat_id` — `BigInteger`: id груп Telegram (`-100…`) не вміщаються в 32 біти |
| `0005_chat_settings_table.py` | таблиця `chat_settings`, `chat_id` — первинний ключ (один рядок на чат), індекс `ix_chat_settings_digest_enabled` | `autoincrement=False`: id дає Telegram, а не база |
| `0006_topics_table.py` | таблиця `topics`, `UNIQUE (chat_id, text)` (`uq_topic_chat_text`), індекс `ix_topics_chat_id` | `keywords` — JSON: слова-фільтр, які модель вибрала з теми |
| `0007_news_event_id.py` | `news.event_id` + індекс `ix_news_event_id` | наявні новини — `NULL`: кожна сама собі подія; нові розбирає `events.py` після збору |
| `0008_news_search_text.py` | `news.original_title`, `news.search_text` (`server_default ''`) | **міграція даних**: наявні новини заповнюються тим самим `search_text_of`, що й застосунок, частинами по 500 рядків |
| `0009_news_lead_brief.py` | `news.lead`, `news.brief` | заповнити нема з чого (модель у міграції не викликаємо) — `NULL`, дозаповнює збирач |
| `0010_analytics_days.py` | таблиця `analytics_days`, первинний ключ — дата | минулі дні заповнити нема з чого — їх дописує збирач, поки новини ще в базі |

??? question "Подумай: `0008` у самій міграції викликає `search_text_of` з коду застосунку. А `0009` для `brief` модель **не** викликає, хоча могла б. Чому різне рішення?"
    `search_text_of` — чиста функція: той самий вхід — той самий результат, без мережі, за мілісекунди. Її
    безпечно виконати в міграції для всіх рядків: міграція лишається передбачуваною і швидкою.

    Виклик моделі — мережа, гроші, ліміти, можливі збої. Міграція, що залежить від зовнішнього API, може впасти на
    середині, стати платною і триватиме годинами на великій базі — а `migrate` у Compose блокує старт `api`. Тому
    `0009` лише додає порожні стовпці, а заповнює їх збирач потроху, «кілька новин за кожен збір». Правило:
    міграція даних — лише з чистими функціями.

    Одна тонкість `0008`: імпорт `from news_hub.search import search_text_of` прив'язує міграцію до коду. Якщо
    колись `search_text_of` зміниться, стара міграція на новій базі порахує вже **новий** текст — для пошуку це
    навіть краще, але це варто знати.

`migrations/env.py` бере адресу бази з `news_hub.db.DATABASE_URL`, а не з `alembic.ini`: застосунок і міграції
завжди дивляться в ту саму базу. Для SQLite вмикається `render_as_batch` (`migrations/env.py:34`) — там немає
`ALTER COLUMN`, і Alembic перебудовує таблицю копіюванням.

Застосування на чистій SQLite-базі — вивід (з запуску `trace_run.py`):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)

$ alembic check
No new upgrade operations detected.
```

`alembic check` порівнює `tables.py` з базою після міграцій: «No new upgrade operations» — моделі й міграції
збігаються. У CI це робить job `postgres` на PostgreSQL 16 ([Що перевіряють тести → CI](test_map.md#ci)); у цьому
запуску перевірено на SQLite.

Що в базі після міграцій (SQLite, `sqlite_master`; таблиці `news` і нові таблиці кроку 9):

```sql
CREATE TABLE news (
	id INTEGER NOT NULL,
	url VARCHAR(500) NOT NULL,
	title VARCHAR(300) NOT NULL,
	source VARCHAR(100) NOT NULL,
	lang VARCHAR(2) NOT NULL,
	category VARCHAR(100) NOT NULL,
	published_time TIME,
	scraped_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL, summary VARCHAR(300), ai_category VARCHAR(30), sentiment VARCHAR(10), keywords JSON, analyzed_at DATETIME, event_id INTEGER, original_title VARCHAR(300), search_text TEXT DEFAULT '' NOT NULL, lead VARCHAR(300), brief VARCHAR(200),
	PRIMARY KEY (id),
	UNIQUE (url)
)
CREATE TABLE chat_settings (
	chat_id BIGINT NOT NULL,
	digest_enabled BOOLEAN NOT NULL,
	digest_hour SMALLINT NOT NULL,
	last_digest_on DATE,
	updated_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (chat_id)
)
CREATE TABLE topics (
	id INTEGER NOT NULL,
	chat_id BIGINT NOT NULL,
	text VARCHAR(200) NOT NULL,
	keywords JSON NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (id),
	CONSTRAINT uq_topic_chat_text UNIQUE (chat_id, text)
)
CREATE TABLE analytics_days (
	day DATE NOT NULL,
	stats JSON NOT NULL,
	created_at DATETIME DEFAULT CURRENT_TIMESTAMP NOT NULL,
	PRIMARY KEY (day)
)
```

Стовпці `0002`, `0007`, `0008`, `0009` дописано в кінець рядка `scraped_at` — так виглядає `ALTER TABLE … ADD
COLUMN` у SQLite. `sa.func.now()` став `CURRENT_TIMESTAMP` — це і є «кожна база отримує свій SQL».

!!! warning "Тести не застосовують міграцій"
    Тестова база створюється з `Base.metadata.create_all` (`tests/integration/conftest.py`, `TestDatabase.create_tables`),
    а не `alembic upgrade head`. Тож зелений `pytest` нічого не каже про міграції. Їх перевіряють три інші
    місця: `alembic upgrade head` + `alembic check` у job `postgres`, тест образу
    `tests/docker/test_image.py::test_migrations_run_on_a_volume` і сервіс `migrate` у smoke-тесті Compose.
    Як додати міграцію і нічого з цього не пропустити — [Як додати новий код](extending.md#migration).

## Індекси і запити, яким вони потрібні { #indexes }

Індекс — як алфавітний покажчик наприкінці книжки: без нього, щоб знайти «бюджет», гортаєш усі сторінки. Але
кожен покажчик треба оновлювати, коли дописуєш сторінку. Тому індекси є лише там, де за ними справді шукають.

| Індекс | Стовпці | Який запит його використовує |
|---|---|---|
| `UNIQUE (url)` у `news` | `url` | `INSERT … ON CONFLICT (url) DO NOTHING` (`repository.py:114`), `409` у `POST /api/news` |
| `ix_news_source`, `ix_news_lang`, `ix_news_category` | по одному | фільтри `GET /api/news?source=&lang=&category=` (`find`, `repository.py:181`) і `GROUP BY` у `/api/news/stats` |
| `ix_news_ai_category`, `ix_news_sentiment` | по одному | фільтри `?ai_category=&sentiment=` і статистика за аналізом |
| `ix_news_event_id` | `event_id` | групування `coalesce(event_id, id)` у `find_events` і `event_members` (`/api/events`, `/api/events/top`) |
| `UNIQUE (url)` у `sources` | `url` | `409` у `POST /api/sources` |
| `uq_subscription_chat_keyword` | `chat_id, keyword` | `ON CONFLICT (chat_id, keyword) DO NOTHING` — повторна підписка нічого не додає (`repository.py:301`) |
| `ix_subscriptions_chat_id` | `chat_id` | `list_for_chat`, `unsubscribe`, `remove_chat` |
| `uq_topic_chat_text`, `ix_topics_chat_id` | `chat_id, text`; `chat_id` | та сама тема двічі — `409` замість дубля; список тем чату |
| `ix_chat_settings_digest_enabled` | `digest_enabled` | `claim_due` — щогодини лише чати з увімкненим дайджестом |
| PK `analytics_days.day` | `day` | один підсумок на день; діапазон днів для трендів |

??? question "Подумай: пошук іде по `search_text`, а індексу на ньому немає. Це помилка?"
    Ні. Пошук — `search_text LIKE '%бюджет%'`, з `%` **спереду** (слово може стояти посередині тексту). Звичайний
    B-tree-індекс шукає за початком рядка, тож для такого `LIKE` він однаково не допоміг би — база все одно
    переглянула б усі рядки.

    Для кількох тисяч новин повний перегляд — мілісекунди. Для мільйонів знадобився б повнотекстовий пошук
    PostgreSQL (`tsvector` + GIN) або триграмний індекс `pg_trgm` — але це вже прив'язка до однієї бази, і SQLite
    у тестах так не вміє ([Частина V](../05_databases/README.md)).

## SQLite і PostgreSQL — що відрізняється { #dialects }

Код один, бази дві: SQLite — локально, у тестах і в образі без `DATABASE_URL`; PostgreSQL — у Compose і в
job `postgres` CI. Різниця сховалась у кількох місцях:

| Що | Де | Чому |
|---|---|---|
| `insert(...).on_conflict_do_nothing()` | `repository.py:119–121`, `:303–306` | `ON CONFLICT` — діалектний синтаксис: `postgresql.insert` чи `sqlite.insert` за `dialect.name` |
| регістр кирилиці в пошуку | `search_text` (`search.py:64`), `repository.py:95` | `casefold()` у Python під час запису; запит — `LIKE` без `lower()`, однаково в обох базах |
| `lower()` з Unicode | `db.py:32` `_unicode_lower` | лишився з кроку 3: вбудований `lower()` SQLite знає лише латиницю |
| пул з'єднань | `db.py:26` | `pool_size=10, max_overflow=20, pool_pre_ping=True` — лише для PostgreSQL |
| міграції | `migrations/env.py:34` | `render_as_batch` лише для SQLite |

Ще одна різниця видна у відповіді API. `DateTime(timezone=True)` у PostgreSQL — `timestamp with time zone`, а
SQLite пояса не зберігає: значення, прочитане з SQLite, повертається без пояса. Свіжий аналіз у запуску (`t11`)
віддав `"analyzed_at":"2026-12-16T12:35:39.080684Z"` — значення з Python, ще не з бази. Клієнт, який порівнює
час, має це враховувати — або працювати з PostgreSQL, як у Compose.

## Redis: що там лежить { #redis }

Redis у News Hub — не одна функція, а цілий набір шухляд з різними правилами: кеш стрічки, кеш відповідей
моделі, лічильники лімітів, статус задач, стан breaker, пам'ять про доставки webhook, «замок» збирача, стани форм
бота і канал живого оновлення. Ось що лежало в ньому після [запуску `t00`–`t27`](request_lifecycle.md#run)
(`redis-cli --scan`, TTL — у секундах на момент перегляду):

```text
job:151934bb9b7e type=hash ttl=86394
job:af7208626bb0 type=hash ttl=86396
llm:analysis:b5bf0e76fdebde35 type=string ttl=604794
login:fail:8c6976e5b5410415bde908bd4dee15df type=string ttl=899
news:v0:list:025d3dc46bc9 type=string ttl=53
news:v1:list:025d3dc46bc9 type=string ttl=54
news:v2:list:025d3dc46bc9 type=string ttl=54
news:version type=string ttl=-1
rate:analyze:127.0.0.1 type=string ttl=54
rate:login:127.0.0.1 type=string ttl=293
rate:scrape:127.0.0.1 type=string ttl=54
webhook:delivery:dd0123456789abcd type=string ttl=596
```

`ttl=-1` — ключ без строку життя: лише `news:version` живе вічно. Решта прибере себе сама.

| Ключ | Тип | TTL | Хто пише | Хто читає | Крок |
|---|---|---|---|---|---|
| `news:version` | рядок-число | немає | `NewsCache.invalidate` — `INCR` (`cache.py:99`) | `NewsCache.key` (`cache.py:77`) | 4 |
| `news:v<версія>:list:<sha1[:12]>`, `…:stats:…` | рядок JSON | 60 (`NewsCache.TTL`) | `list_news`, `news_stats` на промаху | ті самі | 4 |
| `rate:<дія>:<клієнт>` — `scrape`, `analyze`, `login`, `web` | лічильник | вікно з `LIMITS` (60 чи 300) | `RateLimiter.hit` — `INCR` + `EXPIRE NX` в одній транзакції (`middleware.py:145`) | те саме | 4, 7, 8, 9 |
| — клієнт `tg<id>` чи `sub` | | | бот (роль `bot` + `X-Bot-User`) і Mini App — ліміт на людину (`rate_client`) | | 9 |
| — клієнт `collector` | | | збирач за розкладом — той самий `LIMITS["scrape"]` (`collector.py:134`) | | 9 |
| `rate:bot:tg<user_id>` | лічильник | 60 | `RateLimitMiddleware` бота (`bot/middlewares.py:33`) — повідомлення від людини | те саме | 9 |
| `login:fail:<sha256(ім'я)[:32]>` | лічильник | 900 (`LOGIN_FAIL_WINDOW`), від першої невдачі | `LoginGuard.failed` — `INCR` + `EXPIRE NX` (`security.py:159`); успішний вхід — `DEL` | `LoginGuard.retry_after`: ≥ 20 → `429` | 8 |
| `job:<12 hex>` | hash | 86400 (`JOB_TTL`) | `JobStore` — `HSET` + `EXPIRE` у транзакції (`jobs.py:78`) | `GET /api/scrape/jobs/{id}`, `GET /api/analyze/jobs/{id}` | 4, 7 |
| `llm:analysis:<sha256[:16]>` | рядок JSON | 604800 (7 днів) | `AnalysisCache.set` (`analysis.py:97`) | `AnalysisCache.get` | 7 |
| `cb:llm:failures` | лічильник | 300 (`window`), від першого збою | `CircuitBreaker.record_failure` (`llm.py:355`) | те саме | 7 |
| `cb:llm:open` | `1` | 300 (`cooldown`) | `record_failure` після 5 збоїв (`llm.py:358`) | `retry_after` — `TTL` ключа = скільки ще чекати | 7 |
| `webhook:delivery:<id доставки>` | `job_id` | 600 (2 × 5 хв) | `claim_delivery` — `SET … NX EX` (`webhooks.py:86`) | те саме: ключ уже є → повтор, відповідь `200` з цим завданням | 8 |
| `llm:explain:<hash>` | рядок JSON | 7 днів | `assist.explain` (`assist.py:103`) | те саме | 9 |
| `llm:ask:<hash>` | рядок JSON | 600 (`ASK_CACHE_TTL`) | `assist.ask` (`assist.py:141`) — новини змінюються, відповідь живе недовго | те саме | 9 |
| `llm:event:<hash>` | рядок JSON | 3 дні (`EVENT_TTL`) | `assist.analyze_event` (`assist.py:223`): новий сайт у події — новий ключ | те саме | 9 |
| `llm:day:v<PV>:<період>:<день>` | рядок JSON | 26 год (`DAY_TTL`) | підсумок дня (`assist.py:333`) | `POST /api/analytics/summary` | 9 |
| `llm:describe:<sha256[:24]>` | рядок JSON | 7 днів | `describe_news` (`describe.py:97`) | те саме | 9 |
| `search:variants:<sha256[:32]>` | рядок JSON | 7 днів | `search.llm_variants` (`search.py:136`) — варіанти написання слова від моделі | те саме | 9 |
| `web:gnews:<sha256[:32]>` | рядок JSON | 600 | `websearch.web_search` (`websearch.py:106`) | те саме | 9 |
| `collector:slot` | `1` | інтервал збору | `Collector.__call__` — `SET NX EX` (`collector.py:131`): збір не частіше за інтервал, навіть з кількома процесами | те саме | 9 |
| `analytics:snapshot:<день>` | `1` | 26 год | `SET NX EX` (`collector.py:264`) — підсумок дня пишемо раз | те саме | 9 |
| ключі FSM aiogram (`fsm:…`) | рядки | 3600 (`FSM_TTL`, `bot/factory.py`) | `RedisStorage` — стан незакінченої форми бота | те саме | 9 |
| `news:live` | **канал** pub/sub, не ключ | — | `live.publish_news` (`live.py:64`) після збору | `live.listen` (`live.py:99`) у кожному процесі `api` → клієнти WebSocket | 9 |

Ключі кроку 9 і `cb:llm:*` у запуску не з'явились: `FakeLLM` — не справжня модель, тож «для людей» модель не
викликалась, збирач і бот не працювали, збоїв провайдера не було.

Два значення з запуску: `webhook:delivery:dd0123456789abcd` = `af7208626bb0` — `job_id` з `t19`, яке отримали
й повтори `t20`, `t21`; `login:fail:8c6976e5…` = `2` — дві невдалі спроби `t22`. Ім'я в ключі — хешем
(`sha256("admin")[:32]` = `8c6976e5b5410415bde908bd4dee15df`): у Redis не потрапляє довільний рядок від клієнта.

??? question "Подумай: `collector:slot` — це просто `SET NX EX`. Навіщо він, якщо збирач і так запускається раз на `SCRAPE_INTERVAL_MINUTES`?"
    Бо «раз на інтервал» рахує **кожен процес окремо**. Запусти `api` у двох копіях (два воркери uvicorn, два
    контейнери) — і кожен цикл розкладу вирішить, що пора збирати. Два збори одночасно — подвійне навантаження на
    сайти-джерела і подвійні виклики моделі.

    `SET collector:slot 1 NX EX <інтервал>` атомарний: з двох процесів ключ поставить лише один, другий побачить
    «зайнято» і пропустить. А TTL звільнить слот сам, навіть якщо процес-переможець упаде посеред збору. Той
    самий прийом — `analytics:snapshot:<день>`, `webhook:delivery:<id>` і `UPDATE … RETURNING` у
    `claim_due` для дайджесту ([крок 9, збирач](../tutorials/09_telegram_bot/scheduled_collector.md)).

### Версія кешу: від 0 до 7 { #cache-version }

Кеш стрічки не видаляється за шаблоном (`KEYS news:*` блокує Redis) — кожен запис просто збільшує
`news:version`, і старі ключі перестають читатися. Це як нова редакція довідника: старі примірники ніхто не
вилучає з полиць, просто всі беруть останню редакцію, а старі з часом викидає прибиральниця (TTL).

У запуску версія дійшла до `7`, і кожне збільшення має автора:

| Запит | Хто збільшив | Версія | Чому |
|---|---|---|---|
| `t03` `POST /api/scrape` | middleware `invalidate_cache` | 1 | `path == "/api/scrape"`, статус 200 |
| `t06` `PATCH /api/news/1` | middleware | 2 | `path.startswith("/api/news")` |
| `t11` `POST /api/news/2/analyze` | middleware | 3 | те саме |
| `t12` те саме, `"source":"db"` | middleware | 4 | шлях і статус ті самі — хоча дані не змінились |
| `t13` `POST /api/scrape/jobs` | `run_scrape_job` (`jobs.py:97`) | 5 | middleware цей шлях не чіпає — фонова задача збільшує сама, після свого COMMIT |
| `t17` `POST /api/scrape` | middleware | 6 | — |
| `t19` `POST /api/webhooks/scrape` | `run_scrape_job` | 7 | те саме, що `t13` |

```text
--- Redis ---
GET news:version: 7
```

`401` (`t15`, `t16`, `t22`), `409` (`t10`) і `429` (`t18`) версію не змінили: `invalidate_cache` дивиться на
`status_code < 400`. Повтори webhook `t20` і `t21` (`200`) — теж: шлях `/api/webhooks/scrape` middleware не
чіпає, а другого збору, який збільшив би версію сам, не було. Підписка бота `t26` (`201`) — теж ні: шлях
`/api/subscriptions/…` стрічки не стосується.

??? question "Подумай: `t13` і `t19` зберегли 0 нових новин (`news_saved: 0`), а версію однаково збільшили. І `t12` нічого не змінив. Це баг?"
    Це дрібна неефективність, а не баг: кеш скидається частіше, ніж треба, але ніколи не рідше. Middleware і
    `run_scrape_job` не знають, чи щось справді змінилось, тож обирають безпечне: скинути. Ціна — один зайвий
    `SELECT` на наступному запиті стрічки.

    Протилежна помилка — забути скинути кеш, коли дані змінились, — набагато гірша: користувач хвилину бачив би
    стару категорію, хоча `PATCH` відповів `200`. Між «зайва робота» і «неправда на екрані» кеш має обирати
    першу ([крок 4, інвалідація](../tutorials/04_middleware_redis/cache.md#invalidation)).

### Статус задачі — hash { #job-hash }

```text
HGETALL job:151934bb9b7e: {'job_id': '151934bb9b7e', 'kind': 'scrape', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': '168', 'news_saved': '0', 'news_analyzed': '0', 'news_failed': '0', 'created_at': '2026-12-16T12:35:39+00:00', 'finished_at': '2026-12-16T12:35:39+00:00'}
```

Усі значення в Redis — рядки (`'168'`, не `168`): hash зберігає лише рядки. `JobStatus.model_validate`
(`jobs.py:75`) перетворює їх назад на числа й `Literal` — Pydantic тут знову межа довіри, цього разу між Redis і
API. `news_saved: 0` — бо ті самі 168 новин уже зберіг `t03`.

### Якщо Redis недоступний { #redis-down }

Що буде, коли Redis зникне? Відповідь не «усе впаде» і не «нічого не станеться»: кожна частина вирішує сама. Скрипт
[`examples/deep_dive/redis_down.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/deep_dive/redis_down.py)
піднімає застосунок з `REDIS_URL` на порт, де нічого не слухає:

```text
$ cd steps/12_ci_cd && python ../../examples/deep_dive/redis_down.py
GET /health              → 200 {"status":"ok"}
GET /health/ready        → 503 {"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}}
GET /api/news?limit=1    → 200 []
GET /api/news/count      → 200 {"count":0}
GET /api/events/top      → 200 {"hours":24,"events":[],"more":[]}
```

??? question "Подумай: чому застосунок узагалі стартував без Redis? У `lifespan` же `make_redis()`."
    Бо `make_redis()` лише створює клієнт — з'єднання відкривається при першій команді. Тому `/health` (процес
    живий) відповідає `200`, а `/health/ready` (чи можна приймати трафік) — чесні `503` з назвою винятку. Так і
    задумано в [кроці 10](../tutorials/10_docker/health_shutdown.md): «живий» і «готовий» — різні питання.

    Стрічка (`/api/news`) відповідає `200` з бази (база в запуску порожня — тому `[]`): `NewsCache` ловить
    `RedisError`, пише `WARNING` і працює як промах. Лічильник і «головне зараз» працюють — їм Redis не потрібен.

| Хто | Redis упав | Де |
|---|---|---|
| `/health/ready` | `503`, `"redis": "<назва винятку>"` | `api.py:632` |
| `NewsCache` (стрічка, статистика, аналітика) | промах кешу: дані з бази, `WARNING`; запис відповідає `201`, інвалідація пропускається | `cache.py` — `except RedisError` у `key`, `get`, `set`, `invalidate` |
| `AnalysisCache`, кеші `assist`, `describe`, `search`, `websearch` | промах кешу; робота йде далі, лише дорожче | `except RedisError` у `analysis.py:88`, `:98`, `assist.py:90`, `:97`, `describe.py:133`, `search.py:149`, `websearch.py:115` |
| `rate_limit`: збір, аналіз; ліміт пошуку в мережі | fail-open: запит без ліміту, `WARNING` | `middleware.py:196`, `web_lookup` в `api.py` |
| `rate_limit`: вхід | fail-closed: `503` + `Retry-After: 60` | `FAIL_CLOSED_ACTIONS` у `middleware.py` |
| `CircuitBreaker` | вважає себе закритим, LLM викликається | `llm.py:346`, `:361`, `:367` |
| ендпоінти, яким Redis не потрібен | працюють | `GET /api/news/count`, `/api/events/top` у запуску вище |
| `JobStore`, `LoginGuard`, `claim_delivery`, `collector:slot` | виняток не перехоплюється → `500` з `X-Request-ID` (чи збій збору в журналі) | `jobs.py`, `security.py`, `webhooks.py`, `collector.py` |
| бот | ліміт повідомлень і FSM у Redis — бот не відповідає | `bot/middlewares.py`, `RedisStorage` |

Тобто кеші — «прискорення, а не умова роботи», ліміти мають явну політику (вхід закривається, решта
пропускає з попередженням), а статуси задач, доставки webhook і бот без Redis не працюють: там Redis — не
копія, а єдине місце, де лежить стан. Чому кеш і ліміти поводяться по-різному — [Патерни в коді](patterns.md#cache-aside).
У Compose `api` стартує лише після `redis: service_healthy`; якщо Redis зникне вже під час роботи, healthcheck
`api` (той самий `/health/ready`) за кілька перевірок покаже `unhealthy` у `docker compose ps`. Сам Compose трафік
від такого контейнера не відводить — nginx і далі проксіює на `api:8000`.

## Довідка { #reference }

| Що | Де |
|---|---|
| таблиці | 6: `news`, `sources`, `subscriptions`, `chat_settings`, `topics`, `analytics_days` (`tables.py`) |
| міграції | `0001`–`0010`, `alembic upgrade head`, `alembic check` |
| пошук | `news.search_text` (`casefold` у Python) + `LIKE` |
| кеш стрічки | `news:version` + `news:v<n>:<name>:<hash>`, 60 с |
| ключі з `SET NX` | `collector:slot`, `analytics:snapshot:<день>`, `webhook:delivery:<id>` |
| Redis упав | `/health/ready` 503; кеші (стрічка, LLM) і breaker — далі без кешу; ліміти — fail-open, вхід — `503`; задачі, webhook, бот — ні |

## Що далі { #next }

[Патерни проєктування на Python: приклади у FastAPI](patterns.md) — назви для рішень, які ти щойно бачив: Repository, Unit of Work, Cache-aside…
і де кожне з них у коді.

**Офіційна документація:** [SQLAlchemy: Declarative Tables](https://docs.sqlalchemy.org/en/21/orm/declarative_tables.html) — `Mapped` і `mapped_column`; [PostgreSQL: Indexes](https://www.postgresql.org/docs/current/indexes.html) — коли індекс допомагає.
