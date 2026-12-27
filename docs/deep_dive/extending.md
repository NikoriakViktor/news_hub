---
title: "Як додати ендпоінт, міграцію чи кнопку бота у FastAPI"
description: "Рецепти змін у готовому проєкті FastAPI: нове джерело, ендпоінт, дія телеграм бота, міграція, змінна середовища і тест на шари, з файлами й тестами."
---

# Як додати ендпоінт, міграцію чи кнопку бота у FastAPI

**Коротко.** Будь-яку зміну починай з тесту, потім пиши код і перевіряй результат. Для нового ендпоінта пройди список: метод репозиторію, модель, права доступу, порядок маршрутів, кеш і ліміт запитів. Кнопка бота теж потребує ендпоінта, бо бот бере дані лише з API.

> News Hub Deep Dive · сторінка 6 з 6. Код: [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd),
> правила — [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md),
> skill — [`.claude/skills/add-news-source/SKILL.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/.claude/skills/add-news-source/SKILL.md).

> **Що ти винесеш з цієї сторінки.** Шість рецептів найчастіших змін — нове джерело, ендпоінт, дія бота,
> міграція, змінна середовища, тест на шари — з переліком файлів, порядком дій і тестами, які зміна зачепить.
> Рецепти міграції й тесту на шари пройдено на копії фінальної версії: усі виводи справжні.

## Задача { #task }

Тарас береться допомогти з ботом. Дмитро дає йому задачу: «Додай у бот кнопку "Закріплені новини"». Здається — один handler. Але кнопка
бота — це запит до API, отже, потрібен ендпоінт; ендпоінт запису — це токен, список `PUBLIC` у тесті, умова
інвалідації кешу в middleware; закріплення треба десь зберігати — це стовпець і міграція. Один рядок у задачі —
шість файлів у коді.

??? question "Подумай: чому в News Hub так багато місць треба змінити для однієї кнопки? Чи це ознака поганої архітектури?"
    Навпаки — це ціна того, що кожне правило живе **в одному місці**. Права перевіряє лише API, тож бот не
    може «забути» перевірку. Кеш скидає лише middleware, тож жоден ендпоінт не забуде його скинути. Схему бази
    змінює лише міграція, тож сервер і тести не розійдуться.

    Погана архітектура — коли для однієї кнопки треба змінити **одне** місце, але потім виявляється, що в боті
    своя копія перевірки прав, яка розійшлась з API. Тут місць більше, але кожне з них — очевидне, і кожне
    стереже тест. Рецепти нижче — саме цей перелік.

Нижче — рецепти для найчастіших змін: що змінити, у якому порядку і які тести зачеплять зміну (або мають її
зачепити). Порядок у кожному рецепті той самий, що й у кроках книги: **тест → зміна → результат → правило**.

## Нове джерело новин { #news-source }

Спершу вирішити, **яке** це джерело — від цього залежить обсяг роботи. З кроку 9 усі сайти-джерела описано в
одному реєстрі — `news_hub/sites.py`:

```python title="news_hub/sites.py (фрагмент)"
@dataclass(frozen=True)
class Site:
    domain: str                      # без www; піддомени теж належать сайту (auto.rbc.ua)
    name: str                        # як показувати людям
    lang: Lang                       # мова оригіналу — якщо заголовок сам не каже
    group: Group
    feed: str | None = None          # RSS/Atom-стрічка, яку читає збирач (None — збирає парсер сторінок)
    category: str | None = None      # одна категорія на весь сайт; None — з розділу в адресі


SITES: tuple[Site, ...] = (
    Site("rbc.ua", "РБК-Україна", "uk", "ua"),
    Site("pravda.com.ua", "Українська правда", "uk", "ua", "https://www.pravda.com.ua/rss/view_news/"),
    …
    Site("bbc.co.uk", "BBC News", "en", "world", "https://feeds.bbci.co.uk/news/world/rss.xml", "Світ"),
    …
)

ALLOWED_DOMAINS: tuple[str, ...] = tuple(site.domain for site in SITES)
FOREIGN_FEEDS: tuple[str, ...] = tuple(site.feed for site in SITES if site.group != "ua" and site.feed)
```

Реєстр — як список постачальників у ресторані: кухар не приймає продукти від будь-кого, хто постукав у двері,
а лише від тих, хто є в списку. Додати постачальника — один рядок у списку, а не нова перевірка на кожній
кухні. Звідси беруть: `NewsItem` (`only_allowed`, `models.py:136` — чи дозволено домен, мова й категорія за
замовчуванням), збирач (які стрічки читати), API (фільтр `group`) і бот (кнопки «🇺🇦 Україна / 🌍 Світ / ₿ Крипто»).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q1{"RSS 2.0, RSS 1.0<br>чи Atom?"}
    Q2{"домен уже<br>в SITES?"}
    Q3{"збирати через<br>POST /api/scrape?"}
    A["нічого в коді:<br>POST /api/sources + /fetch"]
    B["запис Site у sites.py<br>+ збережена стрічка + тест"]
    C["свій парсер → list[RawNews]<br>+ фікстура + тести"]
    D["ScrapeRequest, collect,<br>only_rbc — рішення безпеки"]

    Q1 -- так --> Q2
    Q2 -- так --> A
    Q2 -- ні --> B
    B --> A
    Q1 -- ні --> C
    C --> Q3
    Q3 -- так --> D
    Q3 -- ні --> B

    class Q1,Q2,Q3 decision
    class A success
    class B,C step
    class D warning
```

### Випадок 1. Ще одна стрічка RSS чи Atom { #rss }

Парсер для неї вже є. Але є два різні входи, і варто знати обидва:

- **збирач за розкладом** читає `FOREIGN_FEEDS` (усі `feed` з реєстру, крім групи `ua`) загальним
  `parse_feed` (`rss.py:98`: RSS 2.0, RSS 1.0, Atom), а українські RSS-джерела з таблиці `sources` —
  `parse_pravda_rss` (`rss.py:125`);
- **адмін через API** — `POST /api/sources` + `POST /api/sources/{id}/fetch` (`api.py:1325`): завантаження через
  `safe_fetch`, розбір `parse_pravda_rss`.

Новина з нового домену не пройде `NewsItem`: `only_allowed` (`models.py:136`) відхилить її з причиною
`очікуємо новину з rbc.ua, pravda.com.ua, epravda.com.ua або світового сайту з реєстру (sites.py)` — у звіті
`rejected`.

| Що | Файл | Що зробити |
|---|---|---|
| зразок стрічки | `tests/fixtures/feeds/<сайт>.xml` | зберегти справжню стрічку — тести в мережу не ходять (так збережено вісім світових стрічок 10.12.2026) |
| тест конвеєра | `tests/unit/test_search_sources.py::test_saved_live_feeds_parse_and_validate` | додати ім'я в `parametrize`: фікстура → `parse_feed` → `validate_news`, усі новини валідні, мова й категорія з реєстру |
| тест реєстру | `tests/unit/test_search_sources.py::test_registry` | там стоїть `len(FOREIGN_FEEDS) == 8` — новий світовий сайт зі стрічкою зробить тест **червоним**, і це правильно: оновити число свідомо |
| межові домени | `tests/unit/test_search_sources.py::test_unknown_sites_rejected`, `tests/unit/test_pravda.py::test_allowed_hosts` | `www.<домен>` — так; `fake<домен>`, `<домен>.evil.com` — ні |
| запис | `news_hub/sites.py` `SITES` | `Site(домен, назва, мова, група, стрічка, категорія)`; точний збіг або піддомен — це вже робить `matches_domain` |

`POST /api/scrape` після цього **не** почне приймати новий домен: сторінки для нього перевіряє окрема функція
`is_rbc_host`, і це закріплено тестом `test_pravda.py::test_scrape_request_still_accepts_only_rbc_pages`.

??? question "Подумай: новий сайт зі стрічкою після запису в `SITES` одразу потрапить у збирач. Чим це ризиковано?"
    Збирач читатиме його **кожен інтервал** на всіх серверах — і для нових новин, можливо, викличе модель
    (опис, переклад заголовка). Стрічка на сотню новин — сотня записів у базі за раз і рахунок за модель.

    Тому збирач бере лише `FOREIGN_PER_FEED` найновіших новин з кожної світової стрічки, а всі світові стрічки
    вимикаються однією змінною `FOREIGN_FEEDS=off`. Перед додаванням стрічки варто перевірити її живим запитом
    через `safe_fetch` — так у docstring `sites.py` записано, скільки `<item>` віддає кожна з восьми.

### Випадок 2. Інший формат: HTML-сторінка чи свій API { #html-source }

Це рецепт skill `/add-news-source` (крок 6), розгорнутий:

1. **Зразок** — у `tests/fixtures/`. Немає зразка — зупинитись.
2. **Тести-специфікація** `tests/unit/test_<джерело>.py`: порядок і дублікати, чисті поля `RawNews`, час
   (місцевий київський), конвеєр «парсер → `validate_news`», межові домени. Запустити — тести мають **впасти**
   (коду ще немає).
3. **Парсер** `news_hub/<джерело>.py`: `def parse_…(text: str) -> list[RawNews]`, нічого не перевіряє, бита
   розмітка — `ValueError` (як `parse_feed`). Імпортує лише `.parser` (`RawNews`) — як `rss.py`.
4. **Запис у реєстрі** — як у випадку 1, з `feed=None` (стрічки немає — збирає парсер сторінок).
5. **Де викликати.** Тут починаються рішення, які не варто ухвалювати мовчки:

| Куди підключити | Що змінюється | Чому обережно |
|---|---|---|
| `POST /api/scrape` | `ScrapeRequest.source` (`api.py:501`) — новий `Literal`; `collect()` (`api.py:774`) — нова гілка; валідатор `only_rbc` (`api.py:507`) | `only_rbc` — захист від SSRF: сервер завантажує лише rbc.ua. Новий сайт тут — новий домен, куди сервер піде на прохання адміна; `test_scrape_request_still_accepts_only_rbc_pages` стане неправдою, а змінювати тести, щоб вони пройшли, правила проєкту забороняють — спершу пояснити рішення |
| збирач за розкладом | `Collector.__call__` (`collector.py:129`) — ще одне джерело до `raw` | збій джерела має потрапити в `report.errors`, а не зупинити збір решти: `except (FetchError, UnsafeURL, ValueError)`, як для стрічок |
| фонова задача | нічого: `run_scrape_job` отримує `collect` ззовні | — |
| бот `/scrape` | нічого: бот викликає `POST /api/scrape` через клієнт API | раніше бот викликав збирач напряму — і це було друге місце, яке легко забути |

6. `pytest`, `mypy --strict news_hub`, `git diff --stat`.

**Тести, які зачепить зміна:** `test_models.py`, `test_search_sources.py`, `test_pravda.py::test_allowed_hosts`,
новий `test_<джерело>.py`; через API — `test_api.py`, `test_sources_ssrf.py`; збирач — `test_bot_api.py`
(`test_collector_runs_once_per_interval`), `test_search_world.py`.

## Новий ендпоінт { #endpoint }

Приклад — уявний `POST /api/news/{news_id}/pin` (закріпити новину) для задачі Тараса. Файли й місця, які він
зачепить:

| # | Що | Де | Навіщо |
|---|---|---|---|
| 1 | тест | `tests/integration/test_<тема>.py` з фікстурою `client` (адмін) і `anon` | спершу червоний: `201` адміну, `401` аноніму, `404` неіснуючій новині |
| 2 | SQL | метод у `NewsRepository` (`repository.py:107`) | ендпоінт SQL не пише; `flush()` — так, `commit()` — ні (COMMIT робить `get_db`) |
| 3 | моделі | Pydantic-класи тіла й відповіді в `api.py` (як `NewsPatch`, `NewsOut` — `api.py:453`); параметри — `Annotated[T, Query(...)] = default` | `422` — від FastAPI, без ручних `if` |
| 4 | ендпоінт | `api.py`: `@app.post(..., dependencies=[AdminDep], responses={404: …}, summary=…, description=…)`, параметри — `RowDep`, `RepoDep` | хто може: `AdminDep` (адмін), `BotDep` (лише бот), `ReaderDep` (людина через бот чи Mini App) |
| 5 | порядок маршрутів | статичні шляхи (`/api/news/search` — `api.py:728`) — **до** `/api/news/{news_id}` (`api.py:953`) | інакше `search` потрапить у `news_id` і отримає `422` |
| 6 | кеш | `invalidate_cache` (`middleware.py:232`) | скидає кеш лише для шляхів `/api/news…`, `/api/scrape` і `/api/sources/…/fetch`; запис деінде (наприклад, `/api/pins`) кеш стрічки **не** скине |
| 7 | rate limit | `limited_action` (`middleware.py:159`) і таблиця `LIMITS` (`middleware.py:61`) | дорога дія (мережа, LLM) — нова дія в `limited_action` і її ліміт у `LIMITS`; бот і Mini App отримають ліміт на людину самі — через `rate_client` |
| 8 | помилки LLM | нічого: `llm_error_handler` (`api.py:429`) спільний | — |
| 9 | заголовки безпеки | нічого: `SecurityHeadersMiddleware` дописує їх до **кожної** відповіді | ендпоінт, що віддає HTML-сторінку зі своїми скриптами, CSP `default-src 'none'` зламає — такий шлях треба додати до `DOCS_PATHS` чи `FRAMEABLE_PATHS` (`middleware.py:74–75`), як `/docs` і `/app` |
| 10 | Postman і smoke | `postman/news_hub.postman_collection.json`; `scripts/smoke.sh`, якщо це шлях користувача | `CLAUDE.md`: нова перевірка — і в CI, і в `smoke.sh` |

Ендпоінт **без** токена — свідоме рішення: додати `("POST", "/api/…")` у `PUBLIC`
(`tests/integration/test_admin_api.py`) з коментарем, чим він захищений замість JWT (як webhook — підписом).
Інакше `test_every_other_endpoint_requires_admin` буде червоним — і це правильно.

??? question "Подумай: `POST /api/news/{id}/pin` — шлях починається з `/api/news`. Чи скине він кеш стрічки, і чи це те, що треба?"
    Так, скине: `invalidate_cache` дивиться на `path.startswith("/api/news")`, метод запису і статус `< 400`.
    І це якраз те, що треба, — якщо стрічка показує закріплені новини першими, після закріплення її кеш
    застарів.

    А от якби Тарас назвав шлях `/api/pins`, кеш **не** скинувся б, і хвилину (TTL 60 с) користувачі бачили б
    стару стрічку. Тож вибір шляху тут теж архітектурне рішення — і тест на це має бути в новому файлі (як
    `test_redis.py` перевіряє, що запис скидає кеш).

**Тести, які зачепить зміна:** новий файл; `test_admin_api.py` (автоматично); `test_api.py::test_openapi_lists_endpoints`,
якщо змінюється перелік у ньому; `test_redis.py`, якщо зачеплено кеш.

## Нова дія бота { #bot-command }

Бот — [клієнт API](architecture.md#bot-client): у нього немає бази, тож нова дія — це майже завжди **дві**
зміни: ендпоінт в API (рецепт вище) і кнопка чи команда в боті, що його викликає. Шлях повідомлення в боті:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph M1["1 · RateLimitMiddleware (outer)"]
        direction LR
        A1["rate:bot:tg&lt;id&gt;"] --> A2{"ліміт<br>є?"}
    end
    subgraph M2["2 · роутер: фільтри згори донизу"]
        direction LR
        B1["стани FSM"] --> B2["Act(дія)<br>parse_input"]
        B2 --> B3["F.text<br>unknown"]
    end
    subgraph M3["3 · InjectMiddleware (inner)"]
        direction LR
        C1["api = client.for_user(id)"] --> C2["is_admin, webapp_url"]
    end
    subgraph M4["4 · handler"]
        direction LR
        D1["await api.pins()"] --> D2["Screen → show()"]
    end
    A2 -->|"так"| M2
    A2 -->|"ні"| R429["«Забагато запитів»<br>один раз за вікно"]
    M2 --> M3 --> M4

    class A1,B1,B2,B3,C1,C2,D1 step
    class A2 decision
    class D2 success
    class R429 error
```

| # | Що | Де | Деталі |
|---|---|---|---|
| 1 | тест | `tests/integration/test_bot.py` з фікстурою `telegram` | `await telegram.say("закріплені")` чи `press(...)` → що бот відповів; двійник відхилить невалідний HTML, як Telegram |
| 2 | ендпоінт | `api.py` — рецепт [вище](#endpoint); для бота — `dependencies=[BotDep]` чи `ReaderDep` | бот не має SQL: дані — лише через API |
| 3 | метод клієнта | `bot/client.py`: модель відповіді (`class Pin(Model)`) і метод `UserApi` | як `subscriptions` (`bot/client.py:347`): `await self._call("GET", "/api/…", "bot")`, відповідь — через `Model.model_validate`; доступ `"admin"` клієнт перевіряє сам і віддає `ApiError(403)` |
| 4 | слова й команда | `ALIASES` (`bot/parsing.py:18`): `"/pins": ("pins", False), "закріплені": ("pins", False)` | `parse_input` перетворює команду, кнопку меню («📌 Закріплені» — емодзі відкидається) і слово на одну дію; другий елемент — чи бере дія аргумент |
| 5 | handler | `bot/handlers.py`: `async def cmd_pins(message: Message, api: UserApi) -> None` | параметри підставляє `InjectMiddleware` за **іменем**: `api`, `is_admin`, `admin_ids`, `webapp_url` (`bot/middlewares.py:44`); aiogram — `state`, `bot`; фільтр `Act` — `args` |
| 6 | реєстрація | `build_router()` (`bot/handlers.py:651`): `router.message(Act("pins"))(cmd_pins)` — **після** станів FSM і **перед** `router.message(F.text)(unknown)` | aiogram перевіряє handlers згори донизу; після «будь-якого тексту» дія не спрацює ніколи |
| 7 | текст | усе ззовні — через `esc` / `link` (`bot/formatting.py:23`, `:28`); довге — `answer_lines` (`bot/handlers.py:87`); екран з кнопками — `Screen` у `bot/views.py` | `split_message` ріже лише між рядками, ≤ 4096 |
| 8 | довідка й меню | `HELP` (`bot/views.py:35`), `COMMANDS` (`bot/factory.py:31`) | меню (кнопка ☰) на обробку не впливає; зараз у ньому 8 команд |
| 9 | помилки | нічого: `ApiError` з API ловить `on_api_error`, текст — `api_error_text` (`bot/handlers.py:609`) | `429` → «Забагато запитів — спробуй через N с», `401` / `403` — текст з API, `502` / `503` — без внутрішніх причин |

??? question "Подумай: адмінську кнопку можна сховати з меню для не-адміна. Навіщо тоді ще перевірка `is_admin` у handler і роль токена в API?"
    Бо меню — це **підказка**, а не захист. Будь-хто може надрукувати `/scrape` руками. `is_admin` у handler —
    ввічливість: людина одразу бачить «лише для адміністратора», без запиту. А справжній замок — у API: клієнт
    підписує токен ролі `admin` лише для людей з `BOT_ADMIN_IDS`, і `require_admin` перевіряє його на сервері.

    Якби хтось обійшов бота й надіслав запит з чужою роллю токена — отримав би `403`, як `t25` у
    [запуску](request_lifecycle.md#run). Три рівні — і лише останній справді захищає.

**Тести, які зачепить зміна:** `test_bot.py`; `test_bot_input.py`, якщо змінюється `parse_input`; новий тест
ендпоінта; `test_admin_api.py` (автоматично — новий маршрут має мати токен).

## Нова міграція { #migration }

Приклад: стовпець `image_url` у `news`. Ось як рецепт пройшов на копії фінальної версії (SQLite) — усі виводи
справжні.

**1. Змінити модель** — `tables.py`:

```python title="news_hub/tables.py (фрагмент)"
    brief: Mapped[str | None] = mapped_column(String(200))
    image_url: Mapped[str | None] = mapped_column(String(500))
```

**2. Переконатися, що база відстає від моделі:**

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
$ alembic check
FAILED: New upgrade operations detected: [('add_column', None, 'news', Column('image_url', String(length=500), table=<news>))]
```

(з виводу `upgrade head` показано останній рядок; повний — [Модель даних → міграції](data_model.md#migrations)).

**3. Згенерувати міграцію** — з номером у стилі проєкту (`--rev-id`), щоб не було випадкового хешу:

```text
$ alembic revision --autogenerate --rev-id 0011 -m "news image_url"
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.schemas
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.tables
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.types
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.constraints
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.defaults
INFO  [alembic.runtime.plugins] setting up autogenerate plugin alembic.autogenerate.comments
INFO  [alembic.autogenerate.compare.tables] Detected added column 'news.image_url'
Generating …/migrations/versions/0011_news_image_url.py ...  done
```

```python title="migrations/versions/0011_news_image_url.py (згенеровано)"
revision: str = '0011'
down_revision: Union[str, Sequence[str], None] = '0010'


def upgrade() -> None:
    """Upgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('image_url', sa.String(length=500), nullable=True))

    # ### end Alembic commands ###


def downgrade() -> None:
    """Downgrade schema."""
    # ### commands auto generated by Alembic - please adjust! ###
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.drop_column('image_url')

    # ### end Alembic commands ###
```

**4. Перечитати очима** (`CLAUDE.md`: «міграцію перечитати очима»). Що шукати — те, що вже виправляли в
`0001`–`0010`:

| Що | Чому |
|---|---|
| `server_default=sa.text('now()')` чи `'(CURRENT_TIMESTAMP)'` | працює лише в одній базі → `sa.func.now()` |
| `nullable=False` у новому стовпці таблиці з даними | наявні рядки не мають значення — міграція впаде на PostgreSQL; або `nullable=True`, або `server_default` (як `search_text` у `0008`) |
| `Integer` для id з Telegram | `BigInteger` (як `chat_id` у `0004`–`0006`) |
| нові індекси | `index=True` у моделі ↔ `create_index` у міграції |
| заповнення наявних рядків | лише чистою функцією, як `search_text_of` у `0008`; виклик моделі чи мережі — ні ([Модель даних](data_model.md#migrations)) |
| `downgrade()` | має відкочувати саме `upgrade()` |
| docstring міграції | у проєкті кожна міграція пояснює «навіщо» і «звірено з моделями» — як `0005`–`0010` |

`batch_alter_table` тут — бо `env.py` вмикає `render_as_batch` для SQLite; у PostgreSQL це звичайний `ALTER TABLE`.

**5. Застосувати, перевірити, відкотити, застосувати знову** (рядки `alembic.runtime.plugins` у `alembic check`
пропущено — вони ті самі, що вище):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, news image_url
$ alembic check
No new upgrade operations detected.
$ alembic downgrade -1
INFO  [alembic.runtime.migration] Running downgrade 0011 -> 0010, news image_url
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0010 -> 0011, news image_url
```

**6. Тести** — і тут пастка. Після зміни моделі й міграції `pytest` на копії дав `630 passed, 8 deselected`
(609 тестів проєкту + 21 тест на шари з розділу [нижче](#architecture-test)): тестова база створюється з
`Base.metadata.create_all`, тож тести бачать **модель**, а не міграцію. Зелений `pytest` не доводить, що міграція
правильна. Доводять:

- `alembic upgrade head` + `alembic check` на **PostgreSQL** — job `postgres` у CI або локально
  ([Що перевіряють тести](test_map.md#real-servers));
- `pytest -m docker` — `test_migrations_run_on_a_volume`;
- `scripts/smoke.sh` — сервіс `migrate` на чистій базі.

??? question "Подумай: навіщо `alembic downgrade -1` і знову `upgrade`, якщо на сервері ми ніколи не відкочуємо?"
    «Ніколи» триває до першого невдалого деплою. Коли нова версія зламалась і треба повернути стару — старий
    код чекає стару схему. Якщо `downgrade()` не працює, повернутись можна лише через резервну копію бази, з
    втратою всього, що записали після неї.

    Цикл «upgrade → downgrade → upgrade» за секунди доводить дві речі: що відкат справді відкочує, і що після
    відкату міграцію можна застосувати знову (вона не лишила по собі «сміття» — індекс, таблицю, тип).

**7. Далі по шарах:** поле в `NewsOut` (`api.py:453`), якщо його має бачити клієнт; поле в `NewNews` і `RETURNING`
`insert_new`, якщо воно потрібне розсилці чи WebSocket; модель у `bot/client.py`, якщо його показує бот; тест в
`test_crud.py`.

## Нова змінна середовища { #env-var }

| # | Що | Де |
|---|---|---|
| 1 | рішення: необов'язкова (немає → частина вимкнена, `503` чи `analysis: false`) чи обов'язкова з перевіркою (погано → `RuntimeError` при старті) | [Патерни в коді → Fail-fast](patterns.md#fail-fast) |
| 2 | читання — у функції `load_…(env: Mapping[str, str] = os.environ)`, як `load_admin_settings` (`security.py:79`), `load_collect_interval` (`collector.py:77`) | тест передає словник, а не змінює `os.environ` (`test_security.py::test_settings_from_env`) |
| 3 | виклик — у `lifespan` (`api.py:131`), результат — у `app.state`, доступ — через залежність | так її підмінить тест; чому `app.state`, а не `Depends(..., scope="lifespan")`, коли значення потрібне й middleware чи фоновим задачам, — [Архітектура проєкту](architecture.md#inside-api) |
| 4 | `.env.example` | обов'язково для Compose; значення з `$` — в одинарних лапках |
| 5 | `docker-compose.yml` | нічого, якщо змінна в `.env`: `env_file: .env` (якір `x-app`) передає її сервісам, що беруть `<<: *app`; адреси сервісів — за іменами (`postgres`, `redis`, `api`), не `localhost`. Інше значення за замовчуванням на сервері — в `environment:` сервісу, як `DOCS_ENABLED: ${DOCS_ENABLED:-false}` у `api` |
| 6 | `tests/integration/conftest.py` | явне тестове значення **до** імпорту `news_hub`, якщо змінна потрібна інтеграційним тестам |
| 7 | таблиця змінних | README кроку і [Архітектура проєкту → конфігурація](architecture.md#config) |

Константи, які читаються під час імпорту (`RATE_LIMIT_REQUESTS` у `middleware.py:51`, `LLM_TIMEOUT` у `llm.py:50`),
простіші, але тест їх уже не змінить без перезапуску інтерпретатора — для нових налаштувань краще `load_…`.

## Тест на шари { #architecture-test }

Шари в News Hub — домовленість ([Архітектура проєкту](architecture.md#layers)): тесту, який заборонив би, скажімо,
`import fastapi` у `repository.py` чи `import sqlalchemy` у боті, у проєкті немає. А домовленість «бот — лише
клієнт API» — найлегша для порушення: один `from ..db import SessionFactory` у `bot/views.py`, і бот знову
ходить у базу повз усі правила API.

??? question "Подумай: граф імпортів на сторінці «Архітектура» вже показує, що бот не імпортує `db`. Навіщо ще й тест?"
    Граф показує, як є **сьогодні**. Тест каже, як має бути **завжди**. Через пів року хтось поспішатиме, додасть
    один імпорт «тимчасово» — і ніхто не перемалює граф. А тест упаде в ту саму хвилину, у hook після правки й у
    CI, з назвою файлу й переліком заборонених імпортів.

    Правило, яке перевіряє машина, — правило. Правило в документації — побажання.

Його можна додати — `ast`, без нових залежностей. Ось такий тест, перевірений на копії фінальної версії:

```python title="tests/unit/test_architecture.py (пропозиція, у проєкті його немає)"
"""Шари — тестом, а не домовленістю: хто з модулів news_hub що не має права імпортувати."""
import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).resolve().parents[2] / "news_hub"

# модуль → бібліотеки, яких у ньому бути не повинно
FORBIDDEN = {
    "parser.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "models.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "rss.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "sites.py": {"fastapi", "sqlalchemy", "redis", "aiogram"},
    "repository.py": {"fastapi", "aiogram", "redis"},
    "analysis.py": {"fastapi", "sqlalchemy", "aiogram"},
    "jobs.py": {"fastapi", "aiogram"},
    "collector.py": {"fastapi", "aiogram"},
    "llm.py": {"fastapi", "sqlalchemy", "aiogram"},
}
# бот — клієнт API: жодного SQL, жодної бази
BOT_FORBIDDEN = {"sqlalchemy", "fastapi"}
BOT_FORBIDDEN_INTERNAL = {"db", "tables", "repository", "api"}


def imported(path: Path) -> tuple[set[str], set[str]]:
    """(зовнішні бібліотеки, внутрішні модулі news_hub) — з дерева розбору, без імпорту файлу."""
    roots: set[str] = set()
    internal: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            roots |= {alias.name.split(".")[0] for alias in node.names}
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                roots.add(node.module.split(".")[0])
            elif node.module:
                internal.add(node.module.split(".")[-1])
    return roots, internal


@pytest.mark.parametrize(("module", "forbidden"), sorted(FORBIDDEN.items()))
def test_layer_does_not_import(module: str, forbidden: set[str]) -> None:
    roots, _ = imported(PACKAGE / module)
    assert not roots & forbidden


@pytest.mark.parametrize("path", sorted((PACKAGE / "bot").glob("*.py")), ids=lambda p: p.name)
def test_bot_is_only_an_api_client(path: Path) -> None:
    roots, internal = imported(path)
    assert not roots & BOT_FORBIDDEN
    assert not internal & BOT_FORBIDDEN_INTERNAL


def test_nobody_imports_api() -> None:
    """api.py — точка збирання: якщо його імпортує інший модуль, шари переплутались."""
    for path in PACKAGE.rglob("*.py"):
        if path.name == "api.py":
            continue
        _, internal = imported(path)
        assert "api" not in internal, path
```

```text
$ pytest -q tests/unit/test_architecture.py
21 passed in 0.12s
```

21 тест: 9 модулів з `FORBIDDEN`, 11 файлів пакета `bot/` і один `test_nobody_imports_api`. І перевірка, що тест
справді ловить порушення: рядок `from ..db import SessionFactory` на початку `bot/views.py` —

```text
>       assert not internal & BOT_FORBIDDEN_INTERNAL
E       AssertionError: assert not ({'client', 'db', 'digest', 'formatting', 'keyboards', 'sites'} & {'api', 'db', 'repository', 'tables'})
FAILED tests/unit/test_architecture.py::test_bot_is_only_an_api_client[views.py]
1 failed, 20 passed in 0.13s
```

Повідомлення каже все: який файл, що він імпортує і що з цього заборонено (`db`). Після відкату рядка — знову
`21 passed`. Тест лежить у `tests/unit/`, тож маркер `unit` він отримує від папки, а hook
`.claude/hooks/unit_tests.py` запускатиме його після кожної правки.

## Перед комітом { #checklist }

| Що змінив | Що запустити |
|---|---|
| будь-що в `news_hub/` | `pytest -m unit` (секунди), `pytest`, `mypy --strict news_hub` |
| `tables.py`, міграції | `alembic upgrade head`, `alembic check`, `alembic downgrade -1` і знову `upgrade`; бажано — на PostgreSQL з `TEST_DATABASE_URL` |
| `bot/` | `pytest tests/integration/test_bot.py tests/unit/test_bot_input.py tests/unit/test_bot_formatting.py` |
| `sites.py` | `pytest tests/unit/test_search_sources.py tests/integration/test_search_world.py` |
| `requirements.txt` | перегенерувати lock: `uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock` (інакше job `supply-chain` впаде); `uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip`; `pytest -m docker` |
| `Dockerfile`, `.dockerignore`, `requirements.lock` | `pytest -m docker` — образ ставить залежності з `--require-hashes` |
| навчальне значення, схоже на секрет (токен у тесті, приклад `.env`) | gitleaks локально тією самою командою, що в CI; справді навчальне — точним рядком у `.gitleaks.toml`, а не папкою |
| `docker-compose.yml`, `nginx/`, `.env.example` | `docker compose config`, `ADMIN_PASSWORD=… ./scripts/smoke.sh` |
| нижню межу залежності | job `min-versions` у CI — або локально `uv pip install --resolution lowest-direct -r requirements-dev.txt` |
| промпт чи модель відповіді LLM | `PROMPT_VERSION` + 1 у модулі промпту (`analysis.py:31`, `assist.py:28`, `describe.py:44`); `pytest -m llm` — лише якщо про це попросили (витрачає квоту) |

Повний перелік jobs — [Що перевіряють тести → CI](test_map.md#ci).

## Довідка { #reference }

| Зміна | Головні файли |
|---|---|
| нове джерело | `sites.py` (+ стрічка в `tests/fixtures/feeds/`, `test_search_sources.py`) |
| новий ендпоінт | `repository.py` → `api.py` (+ `PUBLIC` чи токен, `invalidate_cache`, `LIMITS`) |
| нова дія бота | ендпоінт → `bot/client.py` → `bot/parsing.py` `ALIASES` → `bot/handlers.py` (перед `unknown`) |
| нова міграція | `tables.py` → `alembic revision --autogenerate --rev-id 00NN` → перечитати → upgrade/downgrade/upgrade |
| нова змінна | `load_…` → `lifespan` → `app.state` → залежність; `.env.example` |
| тест на шари | `tests/unit/test_architecture.py` (`ast`, 21 тест) |

## Що далі { #next }

Це остання сторінка розділу. Повернутись до карти — [огляд Deep Dive](README.md); пройти шлях від початку —
[Zero to Hero](../tutorials/README.md).

**Офіційна документація:** [Bigger Applications](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter` і кілька файлів; [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`.
