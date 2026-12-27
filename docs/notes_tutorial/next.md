---
title: "Що робити після CRUD: більший проєкт на FastAPI"
description: "Що будувати на FastAPI після простого CRUD: новинний агрегатор із тих самих частин. Яка деталь нотаток чому відповідає і що там з'являється нового."
---

# Що робити після CRUD: більший проєкт на FastAPI { #next-news-hub }

**Коротко.** Після CRUD візьми проєкт, де дані приходять самі: збір новин за розкладом, перевірка джерел, бот. Його будова та сама, що й у нотаток: роутери, моделі, сховище, міграції й тести. Нове лише те, що з'являється навколо них.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 24 з 24 · [← 23. Django чи FastAPI](django_or_fastapi.md)
> Наступний маршрут: [Zero to Hero: новинний агрегатор](../tutorials/README.md).

> **Що ти винесеш з цього розділу.** Ти побачиш, що великий проєкт книги — новинний агрегатор — побудований з тих самих деталей, які ти щойно зібрав на нотатках. Ти знатимеш, яка деталь нотаток відповідає якій деталі новин і що там з'являється нового, — і зможеш читати складніший проєкт, не гублячись. А ще дізнаєшся, чому новинний бот Дмитра зі «збирача всього» став фільтром і що це змінило в плані.

## Де ми зараз { #where-we-are }

Дмитро пройшов увесь маршрут нотаток. Його API вміє все, що просив Тарас: нотатки лежать у базі й переживають перезапуск, частий список віддається з Redis, а надто старанний клієнт отримує 429. Кожен входить зі своїм паролем і бачить лише свої нотатки, усе це перевіряють тести в CI, мовна модель розбирає мамин вечірній текст на чернетки, а мама відкриває нотатки ще й у браузері. Він розуміє, чому так, а не інакше: кожну деталь він додав сам, коли з'явилась проблема.

Кінець 2021-го. Дмитро дістає ідею, яку відклав на самому початку ([історія маршруту](index.md#story)): Telegram-бот, що збирає новини з десятка сайтів в одне місце. Тепер він знає, з чого починати. Бот — лише клієнт: він уміє слати HTTP-запити, так само як застосунок Тараса. Отже, спершу потрібен сервіс, який **сам збирає новини** з сайтів, зберігає їх у базі й віддає будь-якому клієнту — ботові, застосунку Тараса, браузеру. Звучить як зовсім інший проєкт. Дмитро бере аркуш і розкладає його на деталі, які вже знає.

??? question "Подумай: що з нотаток знадобиться для новин? Спробуй назвати хоча б три деталі, перш ніж читати далі."
    Майже все. Новина — це теж запис з id і полями, як нотатка. Їй потрібні ті самі ендпоінти (список, одна, створити, змінити, видалити), моделі Pydantic для входу й виходу, сховище над базою, сесія на запит, міграції.

    Нового — те, звідки беруться дані: новини не пише користувач, їх **збирає** сам сервер зі сторінок сайту. А ще їх багато і вони приходять одночасно, тому там з'являється `async`.

## Та сама будова — інші назви { #same-shape }

| Нотатки | Новини | Що там нового |
|---|---|---|
| `Note`, `NoteCreate`, `NoteUpdate` (`schemas.py`) | `NewsItem`, `NewsCreate`, `NewsPatch` | `url` з перевіркою `HttpUrl`, категорії, мова |
| `routers/notes.py`, `APIRouter(prefix="/notes")` | `api.py`, ендпоінти `/api/news` | пошук, статистика, `POST /api/scrape` — зібрати новини |
| `NoteStorage` у пам'яті (`api_12_project`) | `NewsStore` ([крок 1](../tutorials/01_fastapi_basics/index.md)) | той самий прийом: сховище — залежність `scope="lifespan"` |
| `NoteStorage` над сесією ORM (`db_03_orm`) | `NewsRepository` ([крок 3](../tutorials/03_sqlalchemy_alembic/repository.md)) | загальний `BaseRepository` для CRUD |
| `NoteRow` (`tables.py`) | `NewsRow` ([крок 3](../tutorials/03_sqlalchemy_alembic/engine_and_table.md)) | `url` з `unique=True`, індекси |
| `get_engine` + `get_session` (`db.py`) | `make_engine` + `get_db` ([сесія на запит](../tutorials/03_sqlalchemy_alembic/session_per_request.md)) | **async**: `AsyncSession`, `await`; `COMMIT` у залежності з `scope="function"` |
| `INSERT` по одній | `INSERT ... ON CONFLICT DO NOTHING` ([CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409](../tutorials/03_sqlalchemy_alembic/crud.md)) | дублікати відсікає база; повтор — `409 Conflict` |
| `0001`, `0002` (Alembic) | `0001_news_table.py` ([міграції](../tutorials/03_sqlalchemy_alembic/alembic.md)) | async-підключення в `env.py` |
| SQLite у файлі | SQLite або PostgreSQL з Docker Compose | справжній сервер бази |
| пошук `Мол` не знаходить «молоко» ([розділ 8](08_raw_sql.md)) | `_unicode_lower` у `db.py` | SQLite отримує Python-функцію `lower`, яка знає кирилицю |
| `add_request_id` + `add_process_time` ([розділ 12](12_middleware.md)) | один middleware `request_context` ([крок 4: middleware](../tutorials/04_middleware_redis/middleware.md)) | номер і час — в одному шарі, рядок журналу через `logging` |
| `NoteCache`: версія в ключі, `INCR` ([розділ 13](13_cache.md)) | `NewsCache`: `news:version`, ключ з хешем параметрів ([крок 4: кеш](../tutorials/04_middleware_redis/cache.md)) | async-клієнт `redis.asyncio`; кешується і стрічка, і статистика |
| `CachedNoteStorage` скидає кеш після `commit()` у сховищі | middleware `invalidate_cache` скидає після успішного запису ([інвалідація](../tutorials/04_middleware_redis/cache.md#invalidation)) | `COMMIT` робить залежність `get_db`, тому скидати можна лише ПІСЛЯ відповіді ендпоінта — у middleware |
| залежність `limit_writes` у `include_router` ([розділ 14](14_rate_limit.md)) | middleware `rate_limit` на `POST /api/scrape*` ([крок 4: rate limit](../tutorials/04_middleware_redis/rate_limit.md)) | async: middleware не блокує сервер; ліміт на дорогий збір, а не на кожну зміну |
| `security.py`: `pwdlib` (Argon2), `create_access_token`, `read_token` ([розділ 15](15_auth.md)) | `security.py`: `hash_password` (bcrypt), `create_access_token`, `decode_token` ([крок 8: адмін і JWT](../tutorials/08_security/admin_jwt.md#token)) | секрет і налаштування — у `AdminSettings` з перевіркою довжини ключа; bcrypt рахується поза циклом подій ([threadpool](../tutorials/08_security/admin_jwt.md#threadpool)) |
| `POST /token` + таблиця `users` (багато користувачів) | один адмін: ім'я і bcrypt-хеш пароля — у змінних середовища `ADMIN_USERNAME`, `ADMIN_PASSWORD_HASH` ([задача](../tutorials/08_security/admin_jwt.md#task)) | читати новини може будь-хто, писати — лише адмін |
| `get_current_user` → `CurrentUser` у залежностях роутера ([розділ 15](15_auth.md#current-user)) | залежність `require_admin` на ендпоінтах запису ([admin-залежність](../tutorials/08_security/admin_jwt.md#admin-dep)) | права не «свої нотатки», а «адмін чи ні» |
| `limit_login`: 5 спроб за 60 с з адреси ([розділ 16](16_owner.md#login-limit)) | ліміт на адресу + `LoginGuard`: невдалі входи на ім'я ([ліміт входу](../tutorials/08_security/admin_jwt.md#login-limit), [блокування](../tutorials/08_security/admin_jwt.md#login-lockout)) | тисяча адрес уже не допоможе перебрати пароль одного імені |
| чужа нотатка → `404` ([розділ 16](16_owner.md#why-404)) | SSRF, підписи вебхуків, тести безпеки ([крок 8](../tutorials/08_security/index.md)) | сервер сам ходить у мережу — нові атаки |
| `LLMClient`, `ClaudeClient`, `FakeLLM`, `get_llm` ([розділ 19](19_llm.md#interface)) | `LLMClient`, `make_llm`, `FakeLLM` ([крок 7: клієнт LLM](../tutorials/07_llm_api/llm_client.md#protocol)) | два провайдери (Gemini і Claude), пул моделей, circuit breaker у Redis ([крок 7](../tutorials/07_llm_api/index.md)) |
| `NoteDrafts` + `parse_drafts`, `<text>` і «дані, не інструкції» ([розділ 19](19_llm.md#parse)) | `NewsAnalysis`, мітки `<news>` ([JSON-схема](../tutorials/07_llm_api/json_schema.md), [ін'єкція](../tutorials/07_llm_api/prompt_injection.md)) | одна повторна спроба, якщо відповідь не пройшла схему; аналіз зберігається в базі й кешується |
| `def`-ендпоінти | `async def`-ендпоінти | збір сторінок паралельно через `aiohttp` |

```mermaid
flowchart LR
    subgraph notes["Нотатки"]
        direction TB
        nr["routers/notes.py"] --> ns["NoteStorage"] --> nt["NoteRow<br>SQLite"]
    end
    subgraph news["Новини"]
        direction TB
        hr["api.py"] --> hs["NewsRepository"] --> ht["NewsRow<br>SQLite / PostgreSQL"]
        sc["scraper.py<br>parser.py"] --> hr
    end
    notes -->|та сама будова| news
    class nr,ns,nt,hr,hs,ht step;
    class sc warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Жовтим — те, чого в нотатках не було: збирач сторінок і парсер. Решта — знайомі тобі шари.

Аркуш з цією архітектурою Дмитро доробив у лютому 2022-го. Далі мав бути перший крок коду.

## 24 лютого { #february-24 }

24 лютого 2022-го почалося повномасштабне вторгнення, і план зупинився. Новин стало нескінченно: десятки каналів, ті самі тривожні заголовки по колу з різних джерел, фейки поруч з перевіреним. Дмитро гортав стрічку годинами, оновлював її вночі, читав той самий заголовок утретє з іншого каналу — і знав від цього не більше. Думскролінг рвав його на шматки.

Якось уночі подзвонила мама. Олена прочитала в каналі без жодного джерела щось страшне і не могла заснути. Вони довго з'ясовували, звідки це взялось, і так і не з'ясували.

Після тієї розмови Дмитро зрозумів: йому не потрібно **більше** новин. Агрегатор, який зносить в одне місце ще більше заголовків, зробить тільки гірше. Потрібен **фільтр**: менше, без дублів, з джерелами, яким довіряєш, і в той час, який обираєш сам, а не тоді, коли рука тягнеться до телефона.

??? question "Подумай: що з аркуша архітектури лишається, а що змінюється, коли «збирач» стає «фільтром»?"
    Будова лишається та сама: сервіс над базою, ендпоінти, кеш, бот як клієнт API. Таблиця вище досі правильна.

    Змінюється мета кожної деталі. Унікальний `url` уже не дрібна охайність, а перший шар фільтра: та сама новина з п'яти збирань не прийде п'ять разів. Ліміт і кеш захищають не лише сервер, а й людину від сотого оновлення. А боту мало вміти «показати все», йому треба вміти показати **головне** і лише тоді, коли просять.

Бот з «зручного агрегатора» стає фільтром — захистом від потоку. Він не замінює офіційні застосунки тривог: про безпеку дбають вони, а бот лише зменшує інформаційний шум.

```mermaid
flowchart TD
    subgraph flow["Потік"]
        direction LR
        src["десяток сайтів<br>і RSS-стрічок"] --> raw["ті самі заголовки<br>по кілька разів"]
    end
    subgraph filter["Фільтр"]
        direction LR
        dup["дубль за url<br>відсікає база"] --> llm["LLM: тема,<br>тональність, підсумок"]
    end
    subgraph digest["Дайджест"]
        direction LR
        sub["підписки<br>на свої слова"] --> dg["головне за темами<br>у зручний час"]
    end
    flow --> filter --> digest
    class src,raw error;
    class dup,llm warning;
    class sub step;
    class dg success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Що це змінює в плані, крок за кроком:

| Потреба людини | Деталь сервісу | Де в книзі |
|---|---|---|
| одна новина з п'яти збирань — це одна новина | `url` з `unique=True`, `INSERT ... ON CONFLICT DO NOTHING` | [крок 3: повний CRUD](../tutorials/03_sqlalchemy_alembic/crud.md) |
| не оновлювати стрічку сто разів поспіль | кеш у Redis, ліміт на збір, фоновий збір | [крок 4](../tutorials/04_middleware_redis/index.md) |
| джерела, яким довіряєш, а не «все підряд» | свій список сайтів і RSS-стрічок; нові джерела додає AI-агент, а перевіряють тести | [крок 6](../tutorials/06_ai_dev_tools/index.md) |
| нічні сотні заголовків не прочитати | LLM: тема, тональність, короткий підсумок; модель помиляється, і тональність — не важливість | [крок 7](../tutorials/07_llm_api/index.md) |
| новини приходять самі, а не через нічне оновлення | Telegram-бот: `/subscribe` на свої слова, `/digest` — головне за темами | [крок 9](../tutorials/09_telegram_bot/index.md) |

Останній рядок — для Олени: вона підпишеться на своє і читатиме короткий дайджест, а не стіну паніки. Решта кроків — тести, безпека, Docker, деплой і CI — потрібні, щоб фільтр не зламався тихо і працював щодня для родини й друзів.

## Як читати новинний агрегатор { #how-to-read }

1. **Почни з [кроку 0](../tutorials/00_first_api/index.md)** — там історія про зламаного бота Тараса, з якої починається News Hub. Основи API з кроку 0 ти вже знаєш з нотаток, тож після історії можна одразу пройти [перевірку себе](../tutorials/00_first_api/readiness.md) і перейти до **[кроку 1](../tutorials/01_fastapi_basics/index.md)** — FastAPI над новинами. Порівнюй з [розділом 7](07_project.md): `NewsStore` — це твій `NoteStorage`, `get_store` з `scope="lifespan"` — твій `get_storage`. Нове — парсер і збирач сторінок: «звідки беруться дані», чого не було в нотатках.
2. **[Крок 2](../tutorials/02_typing_pydantic/index.md)** — модель `NewsItem`: дані з чужого сайту перевіряються на вході, а `/docs` знає поля новини. У нотатках це робила модель `Note`; тут даних ніхто не вводить руками, тому межа довіри — одразу після парсера.
3. **[Крок 3](../tutorials/03_sqlalchemy_alembic/index.md)** — база. Порівнюй з [розділами 9–11](09_engine.md): там та сама пара «engine один раз — сесія на запит», лише з `async`/`await`.
4. **[Крок 4](../tutorials/04_middleware_redis/index.md)** — middleware, кеш і rate limit. Порівнюй з [розділами 12–14](12_middleware.md): ті самі ідеї, але все async, а скидання кешу й ліміт живуть у middleware. Нове — фонові задачі збору.
5. **Кроки 5–12** — тести з моками, LLM, безпека, Telegram-бот, Docker, CI/CD. LLM порівнюй з [розділом 19](19_llm.md): той самий інтерфейс і `FakeLLM`, але два провайдери, пул моделей і circuit breaker. Решти в нотатках немає зовсім.

??? question "Подумай: у нотатках `COMMIT` робив кожен метод сховища (`session.commit()`), а в новинах — залежність `get_db`. Що це змінює?"
    Коли `COMMIT` у залежності, **увесь запит** — одна транзакція: якщо ендпоінт викликав два методи репозиторію і другий упав, не збережеться нічого. У нотатках кожен метод зберігав сам, і цього не було видно, бо кожен ендпоінт робив лише одну зміну.

    У новинах це важливо, а `scope="function"` гарантує, що `COMMIT` відбудеться **до** відповіді: клієнт не отримає `201` за запис, який потім не зберігся. Докладно — [get_db: сесія на запит](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

## Перевір себе { #check }

??? question "Яка деталь новинного агрегатора відповідає твоєму `NoteStorage` з кроку `db_03_orm`?"
    `NewsRepository` з кроку 3: клас над сесією бази, через який ендпоінти читають і пишуть новини, не знаючи SQL.

??? question "Чому в новинах з'являється `async`, а в нотатках його не було?"
    Нотатки пише людина, по одній, — звичайних `def` досить: FastAPI виконує їх у пулі потоків. Новини сервер збирає сам з багатьох сторінок одночасно; поки одна сторінка завантажується, можна чекати на інші. `async`/`await` дає це робити в одному потоці. Докладно — [Частина IV. Асинхронність](../04_async/README.md).

??? question "Навіщо `url` з `unique=True`, якщо в нотатках такого обмеження не було?"
    Сервер збирає новини знову і знову, і та сама новина прийде вдруге. Унікальний `url` на рівні **бази** гарантує, що дубліката не буде, навіть якщо два збори біжать одночасно. Нотатки ж пише людина, і дві однакові нотатки — це нормально.

## Що далі { #next }

[Zero to Hero: новинний агрегатор](../tutorials/README.md) — карта всіх кроків, а далі [крок 0](../tutorials/00_first_api/index.md): бот Тараса зламався від нового дизайну сайту, і з цього починається фільтр Дмитра. Теорія до всього, що ти бачив у нотатках, — у [Книзі FastAPI: теорія](../01_http_and_rest/README.md): HTTP, Pydantic, ядро FastAPI, бази даних.

**Офіційна документація:** [Bigger Applications](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/) — `APIRouter` і кілька файлів; [Tutorial — User Guide](https://fastapi.tiangolo.com/uk/tutorial/) — офіційний порядок тем.
