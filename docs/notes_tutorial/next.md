# 21. Далі: від нотаток до новинного агрегатора { #next-news-hub }

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 21 з 21.
> Наступний маршрут: [Zero to Hero: новинний агрегатор](../tutorials/README.md).

> **Що ти винесеш з цього розділу.** Ти побачиш, що великий проєкт книги — новинний агрегатор — побудований з тих самих деталей, які ти щойно зібрав на нотатках. Ти знатимеш, яка деталь нотаток відповідає якій деталі новин і що там з'являється нового, — і зможеш читати складніший проєкт, не гублячись.

## Де ми зараз { #where-we-are }

Марта пройшла 24 кроки. Її API нотаток уміє все, що просив Тарас: нотатки лежать у базі й переживають перезапуск, частий список віддається з Redis, а надто старанний клієнт отримує 429. Кожен входить зі своїм паролем і бачить лише свої нотатки. Вона розуміє, чому так, а не інакше: кожну деталь вона додала сама, коли з'явилась проблема.

Тепер у неї нова задача: сервіс, який **сам збирає новини** з сайту, зберігає їх у базі й віддає застосунку Тараса. Звучить як зовсім інший проєкт.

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
| `INSERT` по одній | `INSERT ... ON CONFLICT DO NOTHING` ([повний CRUD](../tutorials/03_sqlalchemy_alembic/crud.md)) | дублікати відсікає база; повтор — `409 Conflict` |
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

## Як читати новинний агрегатор { #how-to-read }

1. **Почни з [кроку 1](../tutorials/01_fastapi_basics/index.md)** — FastAPI над новинами. Порівнюй з [розділом 7](07_project.md): `NewsStore` — це твій `NoteStorage`, `get_store` з `scope="lifespan"` — твій `get_storage`. Нове — парсер і збирач сторінок: «звідки беруться дані», чого не було в нотатках.
2. **[Крок 2](../tutorials/02_typing_pydantic/index.md)** — модель `NewsItem`: дані з чужого сайту перевіряються на вході, а `/docs` знає поля новини. У нотатках це робила модель `Note`; тут даних ніхто не вводить руками, тому межа довіри — одразу після парсера.
3. **[Крок 3](../tutorials/03_sqlalchemy_alembic/index.md)** — база. Порівнюй з [розділами 9–11](09_engine.md): там та сама пара «engine один раз — сесія на запит», лише з `async`/`await`.
4. **[Крок 4](../tutorials/04_middleware_redis/index.md)** — middleware, кеш і rate limit. Порівнюй з [розділами 12–14](12_middleware.md): ті самі ідеї, але все async, а скидання кешу й ліміт живуть у middleware. Нове — фонові задачі збору.
5. **Кроки 5–12** — тести з моками, LLM, безпека, Telegram-бот, Docker, CI/CD. LLM порівнюй з [розділом 19](19_llm.md): той самий інтерфейс і `FakeLLM`, але два провайдери, пул моделей і circuit breaker. Решти в нотатках немає зовсім.

??? question "Подумай: у нотатках `COMMIT` робив кожен метод сховища (`session.commit()`), а в новинах — залежність `get_db`. Що це змінює?"
    Коли `COMMIT` у залежності, **увесь запит** — одна транзакція: якщо ендпоінт викликав два методи репозиторію і другий упав, не збережеться нічого. У нотатках кожен метод зберігав сам, і цього не було видно, бо кожен ендпоінт робив лише одну зміну.

    У новинах це важливо, а `scope="function"` гарантує, що `COMMIT` відбудеться **до** відповіді: клієнт не отримає `201` за запис, який потім не зберігся. Докладно — [Сесія на запит і COMMIT](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

## Перевір себе { #check }

??? question "Яка деталь новинного агрегатора відповідає твоєму `NoteStorage` з кроку `db_03_orm`?"
    `NewsRepository` з кроку 3: клас над сесією бази, через який ендпоінти читають і пишуть новини, не знаючи SQL.

??? question "Чому в новинах з'являється `async`, а в нотатках його не було?"
    Нотатки пише людина, по одній, — звичайних `def` досить: FastAPI виконує їх у пулі потоків. Новини сервер збирає сам з багатьох сторінок одночасно; поки одна сторінка завантажується, можна чекати на інші. `async`/`await` дає це робити в одному потоці. Докладно — [Частина IV. Асинхронність](../04_async/README.md).

??? question "Навіщо `url` з `unique=True`, якщо в нотатках такого обмеження не було?"
    Сервер збирає новини знову і знову, і та сама новина прийде вдруге. Унікальний `url` на рівні **бази** гарантує, що дубліката не буде, навіть якщо два збори біжать одночасно. Нотатки ж пише людина, і дві однакові нотатки — це нормально.

## Що далі { #next }

[Zero to Hero: новинний агрегатор](../tutorials/README.md) — з кроку 1. Теорія до всього, що ти бачив у нотатках, — у [Книзі FastAPI: теорія](../01_http_and_rest/README.md): HTTP, Pydantic, ядро FastAPI, бази даних.
