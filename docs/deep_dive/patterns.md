---
title: "Патерни проєктування на Python: приклади у FastAPI"
description: "Патерни проєктування в готовому коді на FastAPI: Repository, Strategy, Adapter, Decorator, Factory, Unit of Work, Pub/Sub, їхня ціна і коли патерн зайвий."
---

# Патерни проєктування на Python: приклади у FastAPI

**Коротко.** Патерн – це назва для рішення, яке повторюється. Repository збирає SQL в одному місці, Strategy дає змінити провайдера, Decorator додає поведінку навколо виклику. Бери патерн, коли проблема вже з'явилася, а не про запас: у цьому проєкті кожен прийшов у тому кроці, де був потрібен.

> News Hub Deep Dive · сторінка 4 з 6. Код: [`steps/12_ci_cd/news_hub/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd/news_hub).
> Ті самі ідеї в Django: [частина VI Django-книги](https://nikoriak.dev/notes_chat_app/06_application_architecture/).

> **Що ти винесеш з цієї сторінки.** Ти навчишся впізнавати в коді News Hub двадцять з гаком повторюваних
> рішень — від Repository до Pub/Sub — і для кожного знатимеш: яку проблему воно розв'язує, де саме стоїть (файл і
> рядок кроку 12), у якому кроці з'явилось і чого коштує. А ще — коли патерн **зайвий** і куди класти новий код.

## Задача { #task }

Код-рев'ю. Тарас пише в коментарі до пул-реквесту: «Навіщо `GuardedLLM`? Можна ж просто
перевіряти breaker на початку `analyze_news`». Дмитро відповідає одним рядком: «Це декоратор — він
працює для будь-якого провайдера і будь-якого виклику, не лише для `analyze_news`». Тарас погоджується за
секунду — бо назва «декоратор» одразу каже, **яку форму** має рішення і **чому** воно таке.

Це і є патерн: **назва для рішення, яке повторюється** — «проблема такого типу розв'язується такою формою
коду». Назва не робить код кращим. Вона допомагає у двох речах: швидко пояснити рішення і впізнати його в
чужому коді.

??? question "Подумай: якщо патерни такі корисні, чому б не почати проєкт з них — одразу закласти Repository, Factory, Strategy, Unit of Work?"
    Бо патерн — відповідь на **проблему**, а на початку проєкту проблем ще немає. Strategy для LLM без другого
    провайдера — зайвий рівень, який треба прочитати, щоб зрозуміти код. Factory з однією реалізацією — те саме.

    У News Hub жоден патерн не з'явився «про запас». Кожен прийшов у тому кроці, де розв'язав конкретну біль:
    Repository — коли SQL почав розповзатися по ендпоінтах (крок 3); Strategy — коли з'явився другий провайдер LLM
    і тестам знадобився третій (крок 7); Pub/Sub — коли процесів API могло стати кілька, а WebSocket-клієнти
    сиділи в різних (крок 9). Тут ми їх лише називаємо й показуємо, де кожен стоїть.

## Каталог { #catalogue }

| Патерн | Яку проблему розв'язує | Де в News Hub | Крок |
|---|---|---|---|
| [Шари](#layers) | зміна в одному місці не ламає інших | `api.py` → `analysis.py` / `jobs.py` / `collector.py` → `repository.py` → `tables.py` | 2–3, 9 |
| [Repository](#repository) | увесь SQL в одному місці; ендпоінт не знає SQL | `repository.py:37` `BaseRepository`, `:107` `NewsRepository` і ще чотири | 3 |
| [Unit of Work — сесія на запит](#unit-of-work) | кілька змін — або всі, або жодної | `db.py:49` `get_db`, `api.py:329` `SessionDep` | 3 |
| [Dependency Injection](#di) | залежність приходить ззовні → її можна підмінити | `api.py:329–446`, `dependency_overrides` у тестах; `InjectMiddleware` у боті | 2, 3, 7, 8, 9 |
| [Strategy через `Protocol`](#strategy) | кілька взаємозамінних реалізацій однієї ролі | `llm.py:108` `LLMClient` | 7 |
| [Adapter](#adapter) | чужий інтерфейс → наш | `llm.py:126` `GeminiClient`, `:215` `AnthropicClient` | 7 |
| [Decorator / Proxy](#decorator) | додати поведінку, не змінюючи об'єкт і його інтерфейс | `llm.py:371` `GuardedLLM` | 7 |
| [Circuit breaker](#circuit-breaker) | не добивати провайдера, який лежить | `llm.py:329` `CircuitBreaker` | 7 |
| [Factory](#factory) | вибір реалізації за конфігурацією — в одному місці | `llm.py:404` `make_llm`, `db.py:24`, `cache.py:34`, `bot/factory.py` | 3, 4, 7, 9 |
| [Cache-aside з версією](#cache-aside) | швидке читання без застарілих даних після запису | `cache.py:51` `NewsCache`, `middleware.py:232` | 4 |
| [Middleware — ланцюжок обробників](#middleware) | одне правило для всіх запитів | `api.py:316–319`, `middleware.py:61` `LIMITS`, `bot/factory.py:58–59` | 4, 9 |
| [Ліміт на ціль, а не лише на джерело](#login-guard) | підбір пароля з багатьох адрес | `security.py:133` `LoginGuard` | 8 |
| [Межа довіри](#trust-boundary) | чужі дані перевіряються один раз, на вході | `models.py` `validate_news`, `analysis.py:43` `NewsAnalysis` | 2, 7 |
| [Fail-fast і вимкнена частина](#fail-fast) | погана конфігурація — помилка при старті, відсутня — `503` | `security.py:79`, `webhooks.py:47`, `bot/settings.py:31`, `llm.py:404`, `collector.py:77` | 8, 9, 11 |
| [Фонова задача зі статусом](#background-job) | довга дія не тримає HTTP-запит | `jobs.py:59` `JobStore`, `:85`, `:110` | 4, 7 |
| [Ідемпотентність](#idempotency) | повтор того самого запиту нічого не ламає | `repository.py:114`, `:301`, `webhooks.py:79`, `collector.py:131` | 3, 8, 9 |
| [Повтор з паузою](#retry) | тимчасовий збій — не привід здаватись | `api.py:185` `register_bot`, `analysis.py:106`, `notify.py:66`, `llm.py:54` | 7, 9, 11 |
| [Liveness і readiness](#health) | «процес живий» ≠ «може відповідати» | `api.py:612` `/health`, `:632` `/health/ready` | 10 |
| [Тестові двійники](#test-doubles) | тест без мережі, ключа й справжнього Telegram | `FakeLLM` (`llm.py:295`), `tests/telegram_twin.py`, fakeredis | 5, 7, 9 |
| [Клієнт API замість спільної бази](#api-client) | одне джерело правил для API, бота й Mini App | `bot/client.py:229` `NewsHubClient`, `api.py:174` `ASGITransport` | 9 |
| [Publish/Subscribe](#pub-sub) | подія з одного процесу — клієнтам у всіх процесах | `live.py:60` `publish_news`, `:96` `listen` | 9 |
| [Цикл розкладу і слот](#scheduler) | періодична робота без cron і без дублів | `collector.py:294` `run_schedule`, `:129` `Collector` | 9 |

Як вони пов'язані між собою — хто кого викликає і де який патерн стоїть:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    BOT["бот<br>NewsHubClient"] -->|"HTTP / ASGI"| MW
    MW["middleware<br>ланцюжок"] --> API["api.py<br>ендпоінти"]
    API -- "Depends — DI" --> REPO["NewsRepository<br>Repository"]
    API -- "Depends — DI" --> GUARD["GuardedLLM<br>Decorator + breaker"]
    API --> AN["analyze_news<br>сценарій"]
    API --> JOB["run_scrape_job<br>фонова задача"]
    SCH["run_schedule<br>цикл розкладу"] --> COL["Collector<br>слот у Redis"]
    COL --> REPO
    COL --> FAN["NewsFanout<br>Pub/Sub"]
    API --> FAN
    AN --> P["LLMClient<br>Strategy, Protocol"]
    GUARD --> P
    P -.-> G["GeminiClient<br>Adapter"]
    P -.-> A["AnthropicClient<br>Adapter"]
    P -.-> F["FakeLLM<br>двійник"]
    MK["make_llm()<br>Factory"] --> G
    MK --> A
    MK --> F
    REPO --> DB["get_db<br>Unit of Work"]
    JOB --> REPO
    API --> C["NewsCache<br>Cache-aside"]

    class BOT,MW,API,AN,JOB,SCH step
    class REPO,C,DB,COL,FAN success
    class P decision
    class GUARD,MK warning
    class G,A,F step
```

## Шари { #layers }

Ресторан з [Архітектури](architecture.md#layers): кухар не виходить до гостей, офіціант не стоїть біля плити.
Кожен знає своє — тому одного можна замінити, не переучуючи решту.

**Де:** розподіл модулів — [Архітектура проєкту → шари](architecture.md#layers); граф імпортів — [там само](architecture.md#imports).

**Навіщо:** `analyze_news` (`analysis.py:106`) не знає HTTP — тому її викликають три різні входи: ендпоінт
`POST /api/news/{id}/analyze` (`api.py:1049`), фонова задача `run_analyze_job` (`jobs.py:127`) і збирач за
розкладом (`collector.py`). Те саме з `NewsRepository`: ендпоінти, задачі, збирач і розсилка працюють з базою
однаково.

??? question "Подумай: колись бот викликав `analyze_news` і `NewsRepository` сам, напряму. Тепер — ні. Шари від цього стали гіршими?"
    Навпаки, межа стала чистішою. Раніше в «шарі входу» було два різних входи до тієї самої логіки — HTTP і
    Telegram, — і кожен сам відкривав сесію, сам перевіряв права, сам рахував ліміт. Тепер у бота лише
    один шар: перетворити повідомлення на HTTP-запит і відповідь — на екран. Уся логіка — за API. Як саме —
    [Клієнт API замість спільної бази](#api-client).

**Крок:** ядро — крок 1 (FastAPI поверх парсера), шар даних — крок 3, сценарії — кроки 4, 7, 9.

## Repository { #repository }

Бібліотекар. Ти кажеш «дай мені детективи 2020 року», а не «піди до третього стелажа, другої полиці». Як саме
книжки розставлені — його справа. Переставить — ти не помітиш.

**Де:** `repository.py:37` `BaseRepository` — `get`, `add`, `delete`, `count` для будь-якої моделі;
`:107` `NewsRepository`, `:286` `SourceRepository`, `:297` `SubscriptionRepository`, `:345`
`ChatSettingsRepository`, `:377` `TopicRepository`.

**Навіщо:** весь SQL — в одному файлі. Ендпоінт пише `await repo.find(lang="uk")`, а не `select(...)`. Коли
`insert_new` знадобилось повертати саме нові новини (крок 9, для сповіщень), а потім ще й `lang`, `source`,
`lead`, `brief` (для WebSocket і карток), змінився один метод — а викликачі (API, задача, збирач) отримали
розширений `RETURNING` безкоштовно.

```python title="news_hub/repository.py (фрагмент)"
async def insert_new(self, items: Iterable[NewsItem]) -> list[NewNews]:
    """Те саме, але повертає саме нові новини (RETURNING лише вставлених рядків) — для сповіщень."""
    rows = [news_values(item) for item in items]
    if not rows:
        return []
    dialect = self._session.get_bind().dialect.name
    stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
        .values(rows).on_conflict_do_nothing(index_elements=["url"]) \
        .returning(NewsRow.id, NewsRow.title, NewsRow.url, NewsRow.lang, NewsRow.source, NewsRow.lead,
                   NewsRow.brief)
    return [NewNews(id=row.id, title=row.title, url=row.url, lang=row.lang, source=row.source, lead=row.lead,
                    brief=row.brief)
            for row in await self._session.execute(stmt)]
```

??? question "Подумай: класичний Repository має абстрактний інтерфейс (`AbstractNewsRepository`) і фейк у пам'яті для тестів. У News Hub їх немає. Чому?"
    Бо фейк у пам'яті не перевірив би найважливішого — **справжнього SQL**: `ON CONFLICT`, `RETURNING`,
    `coalesce(event_id, id)` для подій, `LIKE` по `search_text`, `GROUP BY` у статистиці. Помилка в будь-якому з
    них пройшла б тести з фейком і впала б на сервері.

    Тести ходять у справжню базу — SQLite (у пам'яті чи тимчасовий файл), а в CI ще й PostgreSQL. Це дешевше за
    другу реалізацію: 609 тестів проходять приблизно за 42 с. Ціна — тести інтеграційні, а не модульні; де
    потрібна швидкість без бази, логіка винесена з репозиторію (`validate_news`, `analyze_news`, `events.rank`) і
    тестується в `tests/unit/`.

**Крок:** 3, [Репозиторій](../tutorials/03_sqlalchemy_alembic/repository.md). Методи аналізу — крок 7,
`SourceRepository` — крок 8, решта репозиторіїв, `insert_new` і методи подій — крок 9.

## Unit of Work — сесія на запит { #unit-of-work }

Кошик в інтернет-магазині. Ти кладеш товари, прибираєш, змінюєш кількість — і нічого не списується, доки не
натиснеш «Оплатити». Або оплачено все, або нічого.

**Де:** `db.py:49` `get_db`; `api.py:329` `SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]`.

```python title="news_hub/db.py (фрагмент)"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: одна сесія (і одна транзакція) на HTTP-запит."""
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

**Навіщо:** `AsyncSession` SQLAlchemy — це вже Unit of Work: вона збирає зміни й записує їх однією транзакцією.
`get_db` лише проводить межу: одна транзакція = один HTTP-запит. Репозиторій робить `flush()` (SQL зараз, щоб
отримати `id` і помилки обмежень), але ніколи `commit()` — COMMIT робить той, хто відкрив сесію. Тому
`POST /api/scrape` (вставка 168 новин + `count()`) — або все, або нічого. Окремого класу `UnitOfWork` з
`commit()` / `rollback()` поверх сесії немає — він дублював би `AsyncSession`.

**Та сама межа в інших входах** — і це місце, де найлегше помилитись:

| Вхід | Хто відкриває сесію | Де COMMIT |
|---|---|---|
| HTTP-запит (і бот — він теж HTTP-запит) | `get_db` (`db.py:49`) | після ендпоінта, до відповіді (`scope="function"`) |
| фоновий збір | `run_scrape_job` — `session_factory()` (`jobs.py:94`) | `jobs.py:96`, один на весь збір |
| фоновий аналіз | `run_analyze_job` (`jobs.py:121`) | `jobs.py:135` — **після кожної новини**: збій на 30-й не скасовує 29 оплачених аналізів |
| розсилка | `Notifier` (`notify.py:100`), свій `session_factory()` | `notify.py:108` — видалені підписки заблокованих чатів |
| ранковий дайджест | `MorningDigest` (`notify.py:113`) | одразу після `claim_due` — «сьогодні надіслано» записано до розсилки |
| збирач за розкладом | `Collector` (`collector.py:118`), свої сесії | після кожного етапу збору |

??? question "Подумай: `MorningDigest` комітить «сьогодні надіслано» **до** того, як надіслав дайджест. А якщо розсилка впаде посередині — частина чатів так і не отримає дайджест?"
    Так, і це свідомий вибір між двома поганими варіантами.

    - Комітити **після** розсилки: якщо процес упаде посередині, наступна хвилина розкладу знову знайде ці чати
      «неопрацьованими» — і ті, хто вже отримав, отримають удруге. А якщо процесів API два — обидва надішлють
      дайджест одним і тим самим людям.
    - Комітити **до**: кожен чат забирає рівно один процес (`UPDATE … RETURNING` атомарний), дубля не буде
      ніколи. Ціна — рідкісний пропуск при аварії.

    Для ранкового дайджесту «іноді не прийшов» краще за «іноді прийшов двічі». Для грошей вибір був би
    протилежним — і знадобилась би черга з підтвердженням доставки.

**Крок:** 3, [Сесія на запит](../tutorials/03_sqlalchemy_alembic/session_per_request.md); `scope="function"` —
там само, [#scope](../tutorials/03_sqlalchemy_alembic/session_per_request.md#scope).

## Dependency Injection { #di }

Розетка. Лампа не має власної електростанції — вона просить струм через стандартний роз'єм. Тому лампу можна
перевірити від батарейки, а не від міської мережі.

**Де:** `api.py:329–446` — `SessionDep`, `RepoDep`, `RedisDep`, `CacheDep`, `SessionFactoryDep`, `NotifierDep`,
`LLMDep`, `RowDep`; `api.py:1172` `get_fetch_policy`; `security.py` `AdminDep`, `BotDep`, `ReaderDep`. У боті —
`InjectMiddleware` (`bot/middlewares.py:44`): «Depends для aiogram», кладе в параметри handler `api` (клієнт
API від імені цієї людини), `is_admin`, `admin_ids`, `webapp_url`.

**Навіщо:** ендпоінт не створює залежність, а **просить** її. Тому тест підміняє одну функцію, і весь ланцюжок
бере тестову версію:

```python title="tests/integration/conftest.py (фрагмент)"
def install(self) -> None:
    app.dependency_overrides[get_db] = self.get_db
    app.dependency_overrides[get_session_factory] = lambda: self.factory   # фонові задачі — теж у тестову базу
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
```

| Що підмінюють тести | Залежність | Навіщо вона окремою функцією |
|---|---|---|
| базу | `get_db` | SQLite або `TEST_DATABASE_URL` |
| сесію фонових задач | `get_session_factory` (`api.py:348`) | задача відкриває свою сесію — і має відкрити її в тестовій базі |
| збирача сторінок | `get_scrapers` (`api.py:336`) | без мережі |
| клієнта LLM | `get_llm_client` (`api.py:410`) | `FakeLLM` зі сценарієм; `get_llm` (`api.py:420`) однаково загортає його в breaker |
| що можна завантажувати | `get_fetch_policy` (`api.py:1172`) | локальний тестовий сервер дозволяється **явно**, а не змінною середовища |

`InjectMiddleware` робить для бота те саме, що `Depends` для FastAPI, і з тієї самої причини: handler не створює
клієнта, а отримує готовий, уже «підписаний» від імені людини (`client.for_user(user_id, admin=is_admin)`).
Тест бота передає в диспетчер клієнт з `ASGITransport` над тестовою базою — і handlers навіть не знають, що це
тест.

??? question "Подумай: чому Redis, LLM і бот не стали `Depends(..., scope="lifespan")`, як сховище в кроці 1? Тоді й `app.state` не знадобився б."
    Бо `Depends` існує лише там, де FastAPI обробляє **ендпоінт**. А Redis потрібен і middleware (`rate_limit`,
    `invalidate_cache` — до маршрутизації), і фоновим задачам після відповіді, і циклу розкладу, і слухачу
    `live.listen`, які запускає сам `lifespan`. Їм `Depends` ніхто не розв'яже.

    Тому ресурси, які ділять ендпоінти й «не-ендпоінти», живуть в `app.state`, а ендпоінти дістають їх тонкою
    залежністю (`get_redis`, `get_llm_client`) — і тести однаково підміняють їх через `dependency_overrides`.
    Детально — [Архітектура проєкту → що живе в `api`](architecture.md#inside-api) і
    [Залежності і lifespan](../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

**Крок:** 1 (`NewsStore` через `Depends`), далі — у кожному кроці, де з'являлась нова залежність.

## Strategy через `Protocol` { #strategy }

Таксі. Тобі байдуже, хто за кермом — новачок чи досвідчений водій, «Тойота» чи «Шкода». Важливо, що водій уміє «відвезти з
А в Б». Це і є роль; конкретний водій — стратегія.

**Де:** `llm.py:108`.

```python title="news_hub/llm.py (фрагмент)"
class LLMClient(Protocol):
    """Будь-який провайдер: промпт + системна інструкція + схема відповіді → JSON-текст."""

    name: str

    async def generate(self, prompt: str, *, system: str, schema: type[BaseModel],
                       …) -> LLMReply: ...

    async def aclose(self) -> None:
        """Закрити HTTP-з'єднання клієнта (lifespan при зупинці застосунку)."""
```

**Навіщо:** `analyze_news` викликає `llm.generate(...)` і не знає, хто відповідає: Gemini, Anthropic чи
`FakeLLM`. `Protocol`, а не базовий клас: реалізації ні від чого не успадковуються, mypy перевіряє, що в них є
`name`, `generate` і `aclose` з правильними типами (`mypy --strict` — `Success: no issues found in 43 source files`).

**Крок:** 7, [Спільний інтерфейс LLM](../tutorials/07_llm_api/llm_client.md#protocol).

## Adapter { #adapter }

Перехідник для розетки в подорожі: британська вилка, українська розетка. Ні вилку, ні розетку ти не міняєш —
лише ставиш між ними маленьку річ, що перекладає одну форму в іншу.

**Де:** `GeminiClient` (`llm.py:126`), `AnthropicClient` (`llm.py:215`). У боті — `create_bot(token, api_url)`
(`bot/factory.py:47`): `TelegramAPIServer.from_base(api_url)` направляє той самий `Bot` на двійника.

**Навіщо:** у двох SDK різні виклики, різні помилки, різні поля токенів. Адаптер зводить їх до `LLMReply`
(`text`, `model`, `input_tokens`, `output_tokens`) і до наших винятків:

| SDK | Виклик | Помилка SDK → наша | Токени |
|---|---|---|---|
| google-genai | `client.aio.models.generate_content` | `APIError` з кодом поза `RETRY_NEXT_MODEL` (400, 401, 403…) → `LLMUnavailable` одразу; 404, 408, 429, 500, 502, 503, 504 (`llm.py:54`) і мережеві збої → наступна модель пулу | `prompt_token_count`; вихідні = `candidates_token_count + thoughts_token_count` |
| anthropic | `client.messages.create` | будь-яка `anthropic.APIError` → `LLMUnavailable` | `usage.input_tokens`, `usage.output_tokens` |

Решта застосунку бачить лише `LLMUnavailable`, `InvalidLLMOutput` і `CircuitOpen` — і `llm_error_handler`
(`api.py:429`) перетворює їх на `502` і `503`.

**Крок:** 7, [Пул моделей Gemini](../tutorials/07_llm_api/gemini_pool.md), [JSON Schema](../tutorials/07_llm_api/json_schema.md).

## Decorator / Proxy { #decorator }

Чохол для телефону. Телефон той самий, дзвонить так само, але тепер не б'ється, коли падає. Чохол додає
поведінку, не змінюючи телефон.

**Де:** `llm.py:371` `GuardedLLM`; збирається в `get_llm` (`api.py:420`), в `explain_news` і в збирачі.

**Навіщо:** breaker потрібен **будь-якому** провайдеру. `GuardedLLM` має той самий інтерфейс `LLMClient`, тож
код, що викликає, не змінюється, а поведінка додається обгорткою: перевірити breaker → викликати справжній
клієнт → записати успіх чи збій. Провайдер про breaker не знає. Це і є відповідь Тарасові з [початку сторінки](#task).

**Крок:** 7, [Breaker як обгортка](../tutorials/07_llm_api/circuit_breaker.md#guarded).

## Circuit breaker { #circuit-breaker }

Автоматичний вимикач у щитку. Коротке замикання — і він вибиває, а не дає дротам горіти. Через деякий час
його можна ввімкнути знову й перевірити, чи все гаразд.

**Де:** `llm.py:329` `CircuitBreaker`: `threshold=5`, `window=300`, `cooldown=300`; ключі `cb:llm:failures`,
`cb:llm:open`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph B1["1 · перед викликом"]
        direction LR
        A1["TTL cb:llm:open"] --> A2{"> 0?"}
    end
    subgraph B2["2 · виклик"]
        direction LR
        C1["inner.generate()"] --> C2{"LLMUnavailable?"}
    end
    subgraph B3["3 · збій"]
        direction LR
        D1["INCR cb:llm:failures<br>EXPIRE 300 NX"] --> D2{">= 5?"}
    end
    subgraph B4["4 · відкрити"]
        direction LR
        E1["SET cb:llm:open 1<br>EX 300"] --> E2["DEL failures"]
    end
    subgraph B5["5 · успіх"]
        direction LR
        F1["DEL cb:llm:failures"] --> F2["відповідь"]
    end
    B1 --> B2
    A2 -->|"так"| R503["CircuitOpen<br>503 + Retry-After"]
    C2 -->|"так"| B3
    C2 -->|"ні"| B5
    D2 -->|"так"| B4
    D2 -->|"ні"| R502["LLMUnavailable<br>502"]
    E2 --> R502

    class A1,C1,D1,E1,E2,F1 step
    class A2,C2,D2 decision
    class F2 success
    class R503,R502 error
```

**Навіщо:** Gemini упав — п'ятдесят запитів поспіль чекали б тайм-аут по 30 с і отримали б `502`. Після п'яти
збоїв breaker «відкривається»: п'ять хвилин провайдера не викликаємо зовсім, відповідь — одразу `503` з
`Retry-After`. Стан — у Redis, а не в пам'яті: спільний для всіх процесів `api` і переживає перезапуск. Redis
недоступний — breaker вважає себе закритим (`llm.py:346`, `:361`, `:367` — `except RedisError`): LLM через це
не вимикаємо.

Фонова задача аналізу на `CircuitOpen` зупиняється цілком (`jobs.py:128`): решта новин однаково отримала б `503`.

**Крок:** 7, [Circuit breaker](../tutorials/07_llm_api/circuit_breaker.md).

## Factory { #factory }

**Де:**

| Фабрика | Що вибирає | За чим |
|---|---|---|
| `make_llm()` (`llm.py:404`) | `GeminiClient`, `AnthropicClient`, `FakeLLM` або `None` | `LLM_PROVIDER` і ключі |
| `make_engine()` (`db.py:24`) | пул PostgreSQL або SQLite з `_unicode_lower` | початок `DATABASE_URL` |
| `make_redis()` (`cache.py:34`) | `Redis.from_url` або `fakeredis.FakeAsyncRedis` | `REDIS_URL` (`fakeredis://`) |
| `create_bot()`, `create_dispatcher()` (`bot/factory.py:47`, `:52`) | бот на api.telegram.org чи на двійника; диспетчер з `RedisStorage`, middleware і роутером | параметри, не глобальний `config` |
| `build_router()` (`bot/handlers.py:651`) | **новий** `Router` на кожен диспетчер | aiogram не дає підключити один `Router` до двох `Dispatcher` |

**Навіщо:** вибір реалізації — в одному місці. Код, що користується результатом, не має `if provider == …`.
Фабрики бота з параметрами (а не з глобальним `config`) збирають бота однаково для webhook у FastAPI, для polling
і для тестів.

**Крок:** 3 (`make_engine`), 4 (`make_redis`), 7 (`make_llm`), 9 (бот).

## Cache-aside з версією { #cache-aside }

Шпаргалка біля телефону з номерами, які часто набираєш. Спершу дивишся на шпаргалку; немає номера — шукаєш у
довіднику й дописуєш. Хтось змінив номер — простіше викинути всю шпаргалку й почати нову, ніж шукати рядок.

**Де:** `cache.py:51` `NewsCache`; використання — `api.py:691` `list_news`, `api.py:761` `news_stats`, аналітика;
інвалідація — `middleware.py:232` `invalidate_cache`, `jobs.py:97`, `jobs.py:145`, збирач. Інші кеші того самого
виду — за хешем тексту і `PROMPT_VERSION`: `AnalysisCache` (`analysis.py:77`), `assist.py` (пояснення, питання,
аналіз події, підсумок дня), `describe.py`, `search.py`, `websearch.py`.

**Навіщо:** читання стрічки — найчастіший запит; база потрібна лише на промаху. Інвалідація — не пошук ключів, а
нова версія: `INCR news:version` після COMMIT. Чому саме після COMMIT і саме в middleware — [крок 4](../tutorials/04_middleware_redis/cache.md#commit).
Трасу MISS → HIT → нова версія — [Шлях запиту → кеш](request_lifecycle.md#cache); усі ключі —
[Модель даних → Redis](data_model.md#redis).

`PROMPT_VERSION` — та сама ідея для кешу відповідей моделі: змінили промпт чи модель відповіді — нова версія в
хеші, старі відповіді більше не читаються (`test_analysis.py::test_cache_key_depends_on_prompt_version`).

??? question "Подумай: Redis упав. Кеш стрічки, кеш аналізу й ліміти — що з кожним має статися, і чому не однаково?"
    Кеші — промах: `NewsCache` і `AnalysisCache` ловлять `RedisError`, пишуть `WARNING`, і дані йдуть з бази
    (чи від моделі) — повільніше, але правильно. Кеш — копія, а не джерело правди; `500` для читачів через
    недоступну копію нічого не захищає. Ціна теж видна: без кешу база отримує весь трафік стрічки, тому збій
    має бути помітним — `WARNING` у журналі й чесний `503` на `/health/ready`, який бачить Compose
    ([Модель даних → Redis упав](data_model.md#redis-down)).

    Ліміти — інше питання: «пропустити всіх» вимикає захист. Тому політика обрана для кожної дії явно: збір,
    аналіз і пошук у мережі — fail-open з `WARNING` (ліміт — від зловживань, а не умова роботи), вхід —
    fail-closed, `503` (`FAIL_CLOSED_ACTIONS`): без лічильника спроб пароль підбирають перебором.

**Крок:** 4 (стрічка), 7 (аналіз), 9 (кеші `assist`, `describe`, пошук).

## Middleware — ланцюжок обробників { #middleware }

Пункти контролю в аеропорту: реєстрація, перевірка паспорта, огляд багажу. Кожен пункт або пропускає далі,
або зупиняє тебе сам — і жоден не знає, куди ти летиш.

**Де:** HTTP — `api.py:316–319`: `request_context` → `SecurityHeadersMiddleware` → `rate_limit` →
`invalidate_cache`. Бот — `bot/factory.py:58–59`: `RateLimitMiddleware` (outer) → фільтри роутера →
`InjectMiddleware` (inner) → handler.

**Навіщо:** правила, що стосуються **всіх** запитів (журнал, заголовки безпеки, ліміт, кеш), не копіюються в
кожен ендпоінт. Кожен обробник або передає запит далі (`call_next` / `handler(event, data)`), або відповідає сам
— як `rate_limit` з `429`. Шар заголовків безпеки — інший вид middleware: чистий ASGI, який лише загортає `send`;
чому не ще одна функція з `call_next` — [Життєвий цикл → чистий ASGI](request_lifecycle.md#pure-asgi).

`RateLimiter` (`middleware.py:139`) спільний для всіх входів, а ліміти — одна таблиця `LIMITS`
(`middleware.py:61`): дія → (запитів, секунд). HTTP рахує `rate:<дія>:<клієнт>`; бот — загальний ліміт
повідомлень `rate:bot:tg<user_id>` у своєму middleware. А `/scrape` у боті — це просто `POST /api/scrape` через
клієнт API: його рахує той самий `rate_limit` API, з ключем `rate:scrape:tg<user_id>` (`rate_client` бачить
перевірений токен ролі `bot` і `X-Bot-User`). Окремої «копії» ліміту для бота більше немає — тест
`test_bot.py::test_scrape_uses_the_same_rate_limit_as_api` стоїть саме на цьому.

??? question "Подумай: чому `RateLimitMiddleware` бота — outer, а `InjectMiddleware` — inner?"
    Outer-middleware aiogram виконується **до** фільтрів роутера, inner — лише коли handler уже знайдено. Ліміт
    має рахувати **кожне** повідомлення людини, навіть те, на яке немає handler (спам випадковим текстом), —
    тому outer. А готувати клієнт API, `is_admin` і `webapp_url` є сенс лише для повідомлення, яке справді хтось
    обробить, — тому inner. Та сама логіка, що й у FastAPI: ліміт стоїть раніше за все, що коштує роботи.

**Крок:** 4, [Журнал запитів і request ID](../tutorials/04_middleware_redis/middleware.md); бот — 9,
[Структура бота](../tutorials/09_telegram_bot/bot_structure.md).

## Ліміт на ціль, а не лише на джерело { #login-guard }

**Де:** `security.py:133` `LoginGuard`, виклик — в `admin_token` (`api.py:1147–1164`).

**Було → стало.** Вхід адміна мав один лічильник — `rate:login:<адреса>`, 5 спроб за 300 с. Він рахує **звідки**
прийшла спроба. Атака на єдиного адміна з тисячі адрес його не помічає: кожна адреса робить свої 5 спроб.
`LoginGuard` рахує **на що** спрямовані спроби: лише невдалі входи на одне ім'я, з усіх адрес разом.

| | `rate_limit` (middleware) | `LoginGuard` |
|---|---|---|
| ключ | `rate:login:<адреса>` | `login:fail:<sha256(ім'я.casefold())[:32]>` |
| що рахує | кожну спробу | лише невдалу |
| ліміт | 5 за 300 с (`LOGIN_RATE_*`) | 20 за 900 с (`LOGIN_FAIL_*`) |
| понад ліміт | `429` до ендпоінта | `429` з `Retry-After`, **bcrypt не запускається** |
| успішний вхід | нічого | `DEL` — лічильник з нуля |

**Ціна.** Атакувальник може на 15 хвилин закрити вхід і справжньому адміну — це свідомий обмін: для єдиного
адміна тимчасова блокада краща за необмежений підбір. Ім'я в ключі — хешем: у Redis не потрапляє довільний
рядок від клієнта, а для чужого імені відповідь та сама — ім'я так не вгадаєш.

Поруч — ще дві зміни того самого ендпоінта: bcrypt (~0,17 с у [запуску](request_lifecycle.md#run), `t02`, `t22`)
іде в `run_in_threadpool` (`api.py:1159`) — інакше кожна спроба входу зупиняла б цикл подій для всіх запитів;
відповідь з токеном має `Cache-Control: no-store`.

**Тест:** `test_admin_api.py::test_login_lockout_counts_failures_per_name_from_any_address`,
`test_security.py::test_login_guard_counts_per_name_and_resets_on_success`.

**Крок:** 8.

## Межа довіри { #trust-boundary }

Митниця на кордоні. Багаж перевіряють **один раз**, на вході в країну, — а не в кожному місті. Усередині
вважається, що все вже перевірено.

**Де:** `models.py` `validate_news` — будь-яке джерело (`parse_rbc_news`, `parse_pravda_rss`, `parse_feed`,
`load_snapshot`) повертає `list[RawNews]`, і лише `NewsItem` вирішує, що потрапить у базу; відхилене — у
`rejected`, з причиною. Відповідь LLM — те саме: `analysis.py:43` `NewsAnalysis` з `extra="forbid"`, одна повторна
спроба з текстом помилки (`analysis.py:120–132`), далі — `InvalidLLMOutput` → `502`. Інші межі: підпис webhook
(`webhooks.verify_signature`), `initData` Mini App (`webapp_auth.verify_init_data`), адреса джерела
(`safe_fetch.check_url`), відповідь API в боті (моделі `bot/client.py`).

**Навіщо:** перевірка в одному місці замість `if` по всьому коду. Парсер не перевіряє нічого — тому новий парсер
(RSS у кроці 6, світові стрічки в кроці 9) не міг «забути» перевірку доменів. Дані, яким не віримо, — HTML
чужого сайту, RSS, відповідь моделі, тіло запиту, заголовок новини в промпті (між `<news>` і `</news>`).

**Крок:** 2, [Валідація даних у Python: як відсіяти погані записи](../tutorials/02_typing_pydantic/trust_boundary.md); LLM — 7,
[Промпт-ін'єкція](../tutorials/07_llm_api/prompt_injection.md).

## Fail-fast і вимкнена частина { #fail-fast }

**Де:**

| Функція | Нічого не задано | Задано погано |
|---|---|---|
| `load_admin_settings` (`security.py:79`) | `None` → запис, бот і дії з моделлю — `503` (`security.py:217`) | `JWT_SECRET` < 32 символів чи не bcrypt-хеш → `RuntimeError` при старті; `BOT_ADMIN_IDS` не числа або задано без адмінки → `RuntimeError` |
| `load_webhook_secret` (`webhooks.py:47`) | `None` → `503` (`api.py:1354`) | < 32 символів → `RuntimeError` |
| `load_bot_settings` (`bot/settings.py:31`) | `None` → бота немає | webhook не `https://`, поганий секрет → `RuntimeError` |
| `load_webapp_url` (`bot/settings.py:24`) | кнопки Mini App немає | не `https://` → `RuntimeError` |
| `make_llm` (`llm.py:404`) | `None` → аналіз `503` (`api.py:414`), дії «для людей» — `analysis: false` | невідомий `LLM_PROVIDER` → `ValueError` |
| `load_collect_interval` (`collector.py:77`) | збирача немає | не ціле чи < 5 хвилин → `RuntimeError` |
| `docs_enabled` (`api.py:227`) | `true` — `/docs` є | `0` / `false` / `no` / `off` → `/docs`, `/redoc`, `/openapi.json` вимкнено (`404`); у Compose за замовчуванням `false` |

**Навіщо:** «не налаштовано» і «налаштовано погано» — різні ситуації. Перше — нормальний стан (ключа LLM немає —
решта працює). Друге — помилка, яку краще побачити одразу в журналі старту, ніж як `500` на кожному вході
посеред ночі. Справжній журнал обох випадків — [Огляд → запуск без адмінки](README.md#run).

Друге правило — **одне місце для одного рішення**: «хто адмін» раніше вирішували двічі — бот читав
`BOT_ADMIN_IDS` сам і працював навіть без адмінки API. Тепер список — частина `AdminSettings`, і `BOT_ADMIN_IDS`
без `JWT_SECRET` і хешу — помилка старту (`test_security.py::test_bad_bot_admins_fail_at_start`). Найкращий
приклад — регулярний вираз `BCRYPT_HASH` (`security.py:56`): Compose підставляв `$12` з незакавиченого хешу, і
обрізаний рядок `$2b$12` раніше проходив перевірку «починається з `$2`»
(`test_security.py::test_truncated_hash_fails_at_startup`).

??? question "Подумай: недоступний Telegram при старті — це «не налаштовано» чи «налаштовано погано»? Чи має API падати?"
    Ні те, ні інше: це **тимчасовий збій зовнішнього сервісу**. Токен правильний, просто мережа до Telegram
    зараз лежить. Якщо API впаде — Compose перезапускатиме його по колу, і новини будуть недоступні всім, хоча
    вони від Telegram не залежать. Так і було до кроку 11.

    Тому `register_bot` іде фоновою задачею з повторами (`api.py:185`), а API стартує одразу. Єдиний виняток —
    `401`: неправильний токен повтор не виправить, тож лише запис у журнал і бот вимкнений. Fail-fast — для
    **нашої** помилки конфігурації; для чужої недоступності — повтор з паузою ([нижче](#retry)).

**Крок:** 8 (адмінка, webhook), 9 (бот, збирач, Mini App), 11 (повна перевірка хешу, Telegram у фоні).

## Фонова задача зі статусом { #background-job }

Квитанція в хімчистці. Ти віддаєш куртку, отримуєш номер і йдеш. Потім питаєш за номером: «готово?» — і не
стоїш біля прилавка, доки куртку чистять.

**Де:** `jobs.py:59` `JobStore` — hash `job:<id>` з TTL доба; `run_scrape_job` (`jobs.py:85`), `run_analyze_job`
(`jobs.py:110`); ендпоінти `POST /api/scrape/jobs` → `202` + `job_id`, `GET /api/scrape/jobs/{id}`.

**Навіщо:** збір сайту чи аналіз двохсот новин не повинні тримати HTTP-запит. Відповідь — одразу `202 Accepted`
зі статусом `queued`; клієнт опитує статус. Помилка всередині задачі не губиться: `status: failed` і текст
помилки. Межа рішення — задача в пам'яті процесу ([Архітектура проєкту](architecture.md#inside-api)).

**Крок:** 4, [Фонові задачі](../tutorials/04_middleware_redis/background_jobs.md); аналіз — 7.

## Ідемпотентність { #idempotency }

Кнопка виклику ліфта. Натиснув раз — ліфт їде. Натиснув ще п'ять разів від нетерпіння — ліфт однаково приїде
один раз.

**Де:**

| Що повторюється | Чому нічого не ламається | Де |
|---|---|---|
| збір тих самих новин | `INSERT … ON CONFLICT (url) DO NOTHING` — у журналі `t17`: `news_saved: 0` | `repository.py:114` |
| підписка на те саме слово | `ON CONFLICT (chat_id, keyword) DO NOTHING` → «Підписка … уже є» | `repository.py:301` |
| та сама доставка webhook — і точний повтор, і переслана з новим часом і підписом | `SET webhook:delivery:<id> <job_id> NX EX 600` → повтор отримує `200` з **тим самим** завданням, збір не запускається вдруге | `webhooks.py:79`, `api.py:1410` |
| повторний аналіз | `analyzed_at` уже є → `"source":"db"`, модель не викликається | `api.py:1045` |
| update Telegram, надісланий повторно | відповідь одразу `{"ok": true}`, обробка — після, тож Telegram не має причини повторювати | `api.py:1464` |
| збирач у кількох процесах | `SET collector:slot 1 NX EX <інтервал>` — у слот потрапляє лише один | `collector.py:131` |
| ранковий дайджест у кількох процесах | `UPDATE … WHERE last_digest_on < today RETURNING chat_id` — кожен чат забирає один процес | `repository.py:359` |

Webhook — найкращий приклад «було → стало». Раніше ключем повтору був підпис, а відповіддю — `409`. Але
відправник, який не дочекався відповіді, повторює доставку з **новим** часом — отже, з новим підписом, — і збір
запускався вдруге; а точний повтор отримував `409`, і відправник вважав доставку невдалою. Тепер відправник
надсилає id доставки (`X-Webhook-Delivery`, як `X-GitHub-Delivery`), id входить у підпис, а ключ повтору — id.
Ідемпотентна відповідь — **та сама** відповідь, а не помилка: `t20` і `t21` у
[запуску](request_lifecycle.md#webhook-replay) повернули `job_id` з `t19`. `409` лишився лише для гонки «друга
доставка прийшла, поки перша ще не створила завдання»
(`test_webhooks_api.py::test_resent_delivery_with_new_signature_does_not_scrape_twice`,
`test_webhooks_api.py::test_exact_replay_returns_same_job`).

**Крок:** 3 (`ON CONFLICT`), 8 (webhook), 9 (підписки, слот збирача, дайджест).

## Повтор з паузою { #retry }

**Де:**

| Що | Скільки разів | Пауза | Де |
|---|---|---|---|
| реєстрація бота в Telegram | безкінечно, доки не відповість (крім `401`) | 1, 2, 5, 10, 30, далі 30 с (`TELEGRAM_RETRY_DELAYS`) | `api.py:182–206` |
| невалідна відповідь моделі | 1 повтор, з текстом помилки в промпті | — | `analysis.py:120–132` |
| Gemini: наступна модель пулу | до кінця пулу; лише для кодів `RETRY_NEXT_MODEL` і мережевих збоїв | — | `llm.py:141–200` |
| Anthropic | SDK сам: `max_retries=2` | SDK | `llm.py:229` |
| `429` від Telegram у розсилці | 1 повтор | `retry_after` з відповіді Telegram | `notify.py:66–67` |
| збирач, цикл розкладу | щохвилини (`TICK`); збій однієї задачі не зупиняє цикл | 60 с | `collector.py:294` |

**Навіщо:** тимчасовий збій (мережа, квота) — не привід віддавати помилку. Але повтор без межі — витрата грошей
(LLM) або гальмо (розсилка). Тому кожен повтор обмежений, а там, де він безкінечний (реєстрація бота, розклад),
він у фоні й не блокує API.

## Liveness і readiness { #health }

**Де:** `api.py:612` `GET /health` — `{"status": "ok"}` без бази; `api.py:632` `GET /health/ready` — `SELECT 1` і
`PING`, інакше `503`.

**Навіщо:** `HEALTHCHECK` образу питає `/health`: якщо PostgreSQL упав, перезапуск API не допоможе — тож
контейнер не має ставати «unhealthy». Compose (`depends_on: service_healthy`) питає `/health/ready`: nginx і бот
мають стартувати, коли API справді може відповідати. Назовні — лише `"ok"` чи назва винятку; адреса бази й
текст помилки — у журналі. Відповідь без Redis — `503 {"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}}`
([Модель даних](data_model.md#redis-down)).

**Крок:** 10, [Docker healthcheck без curl і коректна зупинка](../tutorials/10_docker/health_shutdown.md).

## Тестові двійники { #test-doubles }

Каскадер у кіно. Сцена та сама, падіння справжнє, — але актора-зірку не ризикують. А двійник повинен
поводитися як актор: інакше сцена вийде неправдивою.

**Де:** `FakeLLM` (`llm.py:295`) — відповідає за сценарієм (`FakeLLM(['{…}', LLMUnavailable('…')])`) і
запам'ятовує промпти; `tests/telegram_twin.py` — двійник Telegram Bot API з правилами HTML, `403`, `429`;
fakeredis; `fake_scraper` (`tests/integration/conftest.py`); `FetchPolicy` з явним дозволом локального сервера;
фікстура `telegram` (`BotHarness`) — справжній диспетчер бота над справжнім API через `ASGITransport`.

**Навіщо:** 609 тестів без мережі, ключа й справжнього Telegram. Двійник — не мок: він відхиляє невалідний HTML
так само, як Telegram (`can't parse entities`), тож тест ловить справжню помилку екранування. Детально —
[Що перевіряють тести](test_map.md#doubles).

**Крок:** 5 (фейкові сервери), 7 (`FakeLLM`), 9 (двійник Telegram).

## Клієнт API замість спільної бази { #api-client }

Відділення банку і мобільний застосунок. Обидва показують той самий рахунок, але застосунок не має ключа від
сховища — він просить дані в банку. Правила (ліміт переказу, перевірка особи) — в одному місці, і застосунок
не може їх «забути».

**Де:** `bot/client.py:229` `NewsHubClient` — HTTP-клієнт з моделями відповідей; `UserApi` (`bot/client.py:270`)
— запити від імені конкретної людини; `TokenSigner` (`security.py:183`) — бот сам підписує короткі JWT ролі
`bot` чи `admin`; `X-Bot-User` — id людини. Webhook — `NewsHubClient("http://news_hub", signer,
transport=httpx.ASGITransport(app=app))` (`api.py:174`), polling — справжній HTTP до `API_URL`.

**Навіщо:** у кроці 9 бот спершу працював з базою напряму — і кожне правило API (ліміти, перевірка слова, хто
адмін) довелося б дублювати в боті. Тепер бот — такий самий клієнт, як Mini App чи Postman. Це ідея **BFF**
(Backend for Frontend) навиворіт: не окремий бекенд для клієнта, а один бекенд і тонкий клієнт, що лише
перекладає «кнопки» на HTTP. Запуск: адмінський токен на службовому ендпоінті бота — `403`, клієнт
бота — `201` ([Архітектура проєкту → бот](architecture.md#bot-client)).

??? question "Подумай: кожна кнопка тепер — серіалізація JSON туди й назад, хоча бот у режимі webhook живе в тому самому процесі. Хіба це не марнування?"
    Марнування — мікросекунди на JSON. Виграш — **одне** місце для правил і перевірок, а ще: бот можна
    винести в окремий процес (polling, сервіс `bot`) **без жодної зміни коду**, лише змінивши транспорт. А тести
    бота перевіряють заразом і API: `BotHarness` ганяє справжні запити через усі middleware.

    Межа цього рішення — швидкість, коли запитів дуже багато, і складні транзакції через кілька ендпоінтів. Для
    бота новин ні те, ні інше не загрожує. Архітектурний тест, що не дасть боту знову імпортувати базу, —
    [Як додати новий код](extending.md#architecture-test).

**Крок:** 9, [Структура бота → клієнт API](../tutorials/09_telegram_bot/bot_structure.md#bot-api).

## Publish/Subscribe { #pub-sub }

Радіостанція. Диктор говорить у мікрофон один раз — і його чують усі приймачі, налаштовані на хвилю. Диктор не
знає, скільки їх і де вони. А якщо приймач вимкнений — повідомлення для нього просто пропало.

**Де:** `live.py:60` `publish_news` — `PUBLISH news:live <JSON>`; `live.py:96` `listen` — фонова задача
`lifespan` у **кожному** процесі API: `SUBSCRIBE news:live` → `ConnectionManager.broadcast` усім WebSocket-клієнтам
цього процесу. Публікує `NewsFanout` після кожного збору.

**Навіщо:** WebSocket-з'єднання Mini App живе в пам'яті одного процесу. Якщо процесів API два, а збір відбувся
в першому, клієнти другого нічого б не дізнались. Канал Redis з'єднує процеси: публікує той, хто зібрав, отримує
кожен, хто слухає. У [запуску](request_lifecycle.md#background) клієнт `/ws/news` отримав `type=news items=168`
одразу після `t03`.

??? question "Подумай: Pub/Sub Redis не зберігає повідомлень — хто не слухав у момент публікації, той пропустив. Чи не загубить Mini App новини?"
    Загубить повідомлення — так, але не новини. Новини лежать у базі; канал лише каже «з'явилось нове, онови
    екран». Mini App, що перепідключилась після розриву, просто перечитає `GET /api/news`. Тому тут достатньо
    «вогню й забуття» Pub/Sub.

    Якби кожне повідомлення було цінним саме по собі (платіж, замовлення), знадобився б **Redis Streams** чи
    черга з підтвердженням — повідомлення лежить, доки отримувач не скаже «отримав». Детально —
    [WebSocket → hub](../09_integrations/websockets.md#hub).

**Крок:** 9.

## Цикл розкладу і слот { #scheduler }

Будильник і табличка «зайнято» на дверях переговорної. Будильник дзвонить щохвилини, але ти йдеш у
переговорну, лише якщо пора і табличка вільна. Хто зайшов — вішає табличку на годину.

**Де:** `collector.py:294` `run_schedule` — фонова задача `lifespan`: кожні `TICK = 60` с викликає кожну задачу
(`Collector`, `MorningDigest`). Задача сама вирішує, чи пора: збирач — слотом `SET collector:slot NX EX`
(`collector.py:131`), дайджест — `UPDATE … RETURNING` у базі (`ChatSettingsRepository.claim_due`).

**Навіщо:** періодичний збір без окремого cron-контейнера і без Celery beat. І без дублів, навіть коли
процесів API кілька: «пора» вирішує не годинник процесу, а атомарна операція в Redis чи базі. Збій однієї
задачі не зупиняє цикл (`except Exception` + `logger.exception`).

??? question "Подумай: чому перший запуск — через `TICK` після старту, а не одразу?"
    Коментар у `collector.py:294` пояснює: спершу API має стартувати повністю. А короткий запуск — тест з
    `lifespan`, перевірка контейнера в CI — не повинен встигнути торкнутися бази з фонової задачі. Інакше тест,
    що просто піднімає застосунок і перевіряє `/health`, раптом почав би збирати новини з мережі.

**Крок:** 9, [FastAPI: запуск задачі за розкладом без Celery](../tutorials/09_telegram_bot/scheduled_collector.md).

## Коли патерн — зайвий { #when-not }

Кожен патерн — ще один рівень, який треба прочитати, щоб зрозуміти код. Він окупається, коли розв'язує
**наявну** проблему. У News Hub кілька «класичних» рішень свідомо не застосовано:

| Чого немає | Чому |
|---|---|
| абстрактний `AbstractNewsRepository` + фейк у пам'яті | одна реалізація; тести на SQLite швидкі й перевіряють справжній SQL |
| окремий клас `UnitOfWork` | `AsyncSession` уже ним є; межу транзакції проводить `get_db` |
| сервісний шар `services/` для кожної дії | більшість ендпоінтів — «репозиторій + перевірка»; сценарій виноситься, коли в нього з'являється другий виклик (`analyze_news` — три входи) |
| черга задач (Celery, RQ, arq) | задачі короткі, процес один; `BackgroundTasks` + статус у Redis + цикл розкладу достатньо — межу описано в [Архітектура проєкту](architecture.md#inside-api) |
| інтерфейс «на майбутнє» з однією реалізацією | `LLMClient` виправданий: провайдерів справді два, а тестам потрібен третій — `FakeLLM` |
| окремий брокер повідомлень (Kafka, RabbitMQ) | Pub/Sub Redis покриває «онови екран»; Redis уже є |

## Куди класти новий код { #where }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0{"це дія<br>в боті?"}
    Q1{"знає про HTTP:<br>запит, статус?"}
    Q2{"стосується<br>кожного запиту?"}
    Q3{"пише чи читає<br>базу?"}
    Q4{"перевіряє чужі<br>дані?"}
    Q5{"розбирає джерело<br>новин?"}
    BT["bot/handlers.py + bot/client.py<br>і ендпоінт в api.py"]
    EP["api.py<br>тонкий: розібрати, викликати, відповісти"]
    MWN["middleware.py"]
    RP["repository.py<br>метод репозиторію"]
    MD["models.py · analysis.py<br>модель Pydantic"]
    PR["новий модуль<br>→ list[RawNews]"]
    SC["функція сценарію<br>без FastAPI: analysis, jobs, notify"]

    Q0 -- так --> BT
    Q0 -- ні --> Q1
    Q1 -- так --> Q2
    Q2 -- так --> MWN
    Q2 -- ні --> EP
    Q1 -- ні --> Q3
    Q3 -- так --> RP
    Q3 -- ні --> Q4
    Q4 -- так --> MD
    Q4 -- ні --> Q5
    Q5 -- так --> PR
    Q5 -- ні --> SC

    class Q0,Q1,Q2,Q3,Q4,Q5 decision
    class BT,EP,MWN step
    class RP,MD,PR,SC success
```

Конкретні рецепти з переліком файлів і тестів — [Як додати ендпоінт, міграцію чи кнопку бота у FastAPI](extending.md).

## Що далі { #next }

[Тести FastAPI проєкту: що перевіряють, а що пропускають](test_map.md) — як кожен з цих патернів перевіряється і що в тестах справжнє.

**Офіційна документація:** [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`; [Advanced Dependencies](https://fastapi.tiangolo.com/uk/advanced/advanced-dependencies/) — `scope`, `max_concurrency`; [SQLAlchemy: Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html) — `commit`, `rollback`, `flush`.
