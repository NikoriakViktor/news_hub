---
title: "Як зменшити витрати на LLM API: база, кеш у Redis"
description: "Як не платити мовній моделі двічі за той самий текст: результат у базі, кеш у Redis за хешем тексту й версією промпту, окремий ліміт запитів."
---

# Як зменшити витрати на LLM API: база, кеш у Redis

**Коротко.** Не питай модель двічі про те саме. Спершу шукай результат у базі, потім у кеші Redis за хешем тексту, і лише тоді роби платний запит. У ключ кешу додай версію промпту, щоб після його зміни не отримувати старі відповіді. Дорогому ендпоінту постав власний ліміт.

> Крок 7 · розділ 6 з 7. Код: [`news_hub/tables.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/tables.py), [`migrations/versions/0002_llm_analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/migrations/versions/0002_llm_analysis.py), [`news_hub/analysis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/analysis.py) (`AnalysisCache`), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/07_llm_api/news_hub/middleware.py).
> Приклад: [`examples/llm_api/cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/cache_demo.py).
> Теорія: [Частина V. Бази даних](../../05_databases/README.md), [Частина VI. Middleware, кеш, фонові задачі](../../06_middleware_cache_jobs/README.md), [LLM API: токени](../../09_integrations/llm_api.md#tokens).

> **Що ти винесеш з цього розділу.** Ти навчишся зберігати платну відповідь там, де її шукатимеш: результат — у рядку новини (нові колонки й міграція), а за хешем тексту — у кеші Redis з версією промпту в ключі. Ти пройдеш три шари від найдешевшого — база → кеш → модель — і побачиш, що той самий заголовок після видалення й нового збору не коштує ані токена. А ще дорогий ендпоінт отримає власний rate limit.

## Задача { #task }

Аналіз коштує токенів, а безкоштовний ключ Gemini обмежений запитами за хвилину й за добу. Тож модель має бачити кожен текст **один раз**: ні повторний запит на ту саму новину, ні той самий заголовок після `DELETE /api/news` і нового збору не повинні йти до провайдера.

Дмитро тричі на день натискає «оновити аналіз», а раз на тиждень чистить базу і збирає новини заново. Половина заголовків при цьому — ті самі.

## Спершу — простий Python { #plain-python }

Найпростіший кеш — словник за `id` новини. Перевіримо на трьох запитах: новина 1, знову новина 1, і новина 169 — той самий заголовок після видалення й нового збору — [`cache_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/llm_api/cache_demo.py):

```python title="examples/llm_api/cache_demo.py (фрагмент)"
    by_id: dict[int, str] = {}
    calls = 0
    for news_id in (1, 1, 169):            # 169 — той самий заголовок після DELETE і нового збору
        if news_id not in by_id:
            calls += 1
            by_id[news_id] = f"аналіз «{TITLE}»"
```

??? question "Подумай: скільки разів модель побачить цей заголовок?"
    ```text
    $ python examples/llm_api/cache_demo.py
    --- простий Python: словник за id новини ---
    викликів моделі: 2 | ключі: [1, 169]
    ```

    Двічі. Словник за `id` захищає від повтору **тієї самої новини**, але не від **того самого тексту** з новим `id`. А ще словник живе в пам'яті одного процесу й зникає з перезапуском.

## Проблема { #problem }

Нам потрібні два різні «архіви»:

1. **Аналіз конкретної новини** — щоб стрічка, фільтри й статистика бачили його. Це дані новини, їм місце в її рядку в базі.
2. **Аналіз конкретного тексту** — щоб не платити вдруге за той самий заголовок, хоч би який `id` він мав. Це кеш, і ключ у нього — сам текст (його хеш).

І третє: коли змінюється промпт чи схема, старі відповіді з кешу вже не годяться.

## Ідея: бюро перекладів з картотекою { #idea }

У бюро перекладів дві картотеки:

| Бюро перекладів | News Hub |
|---|---|
| папка клієнта: переклад, вкладений у його справу | колонки аналізу в рядку `news` |
| загальна картотека «вже перекладені тексти» за першими словами | Redis `llm:analysis:<хеш заголовка>` |
| штамп «редакція словника 2025» на картці; нова редакція — старі картки не беремо | `PROMPT_VERSION` у хеші |
| спершу папка клієнта, потім картотека, і лише потім — перекладач | база → кеш → модель |

## Зміна 1: результат — у рядку новини { #db }

```python title="news_hub/tables.py (фрагмент)"
    # Аналіз LLM (крок 7): NULL — ще не аналізували
    summary: Mapped[str | None] = mapped_column(String(300))
    ai_category: Mapped[str | None] = mapped_column(String(30), index=True)
    sentiment: Mapped[str | None] = mapped_column(String(10), index=True)
    keywords: Mapped[list[str] | None] = mapped_column(JSON)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
```

```mermaid
erDiagram
    news {
        int id PK
        string url UK "String(500)"
        string title "String(300)"
        string source "index"
        string lang "index"
        string category "розділ сайту, index"
        time published_time "nullable"
        datetime scraped_at "server_default now()"
        string summary "крок 7, String(300), nullable"
        string ai_category "крок 7, String(30), index"
        string sentiment "крок 7, String(10), index"
        json keywords "крок 7, nullable"
        datetime analyzed_at "крок 7, NULL = ще не аналізували"
    }
```

??? question "Подумай: чому всі нові колонки `nullable`, а не, скажімо, `sentiment` з типовим значенням «нейтральна»?"
    Бо «нейтральна» — це **відповідь**, а «ще не аналізували» — це **відсутність відповіді**. Якби всі наявні 168 рядків отримали «нейтральна», статистика збрехала б, а пакетний аналіз не знайшов би, що аналізувати. `NULL` в `analyzed_at` чесно каже «ще ні» — і саме за ним шукає `find_unanalyzed`.

Міграцію згенеровано `alembic revision --autogenerate` і перечитано очима:

```python title="migrations/versions/0002_llm_analysis.py (фрагмент)"
def upgrade() -> None:
    """Upgrade schema."""
    with op.batch_alter_table('news', schema=None) as batch_op:
        batch_op.add_column(sa.Column('summary', sa.String(length=300), nullable=True))
        batch_op.add_column(sa.Column('ai_category', sa.String(length=30), nullable=True))
        batch_op.add_column(sa.Column('sentiment', sa.String(length=10), nullable=True))
        batch_op.add_column(sa.Column('keywords', sa.JSON(), nullable=True))
        batch_op.add_column(sa.Column('analyzed_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.create_index(batch_op.f('ix_news_ai_category'), ['ai_category'], unique=False)
        batch_op.create_index(batch_op.f('ix_news_sentiment'), ['sentiment'], unique=False)
```

- **Усі колонки `nullable`.** Наявні рядки лишаються «ще не аналізованими» (`NULL`), дані не переписуються. Новину зберігаємо одразу, аналізуємо пізніше (або ніколи).
- **`batch_alter_table`** — бо `env.py` вмикає `render_as_batch` для SQLite (там немає `ALTER COLUMN`); у PostgreSQL це звичайні `ALTER TABLE`.
- **Індекси** на `ai_category` і `sentiment` — під нові фільтри `GET /api/news?ai_category=…&sentiment=…`.

Перевірка на SQLite: вгору, вниз і знову вгору (запуск у тимчасовій базі):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
$ alembic downgrade 0001
INFO  [alembic.runtime.migration] Running downgrade 0002 -> 0001, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
```

```text
колонки: ['id', 'url', 'title', 'source', 'lang', 'category', 'published_time', 'scraped_at', 'summary', 'ai_category', 'sentiment', 'keywords', 'analyzed_at']
індекси: ['ix_news_sentiment', 'ix_news_ai_category', 'ix_news_source', 'ix_news_category', 'ix_news_lang', 'sqlite_autoindex_news_1']
```

Запис — один метод репозиторію; пакетна задача бере новини, де `analyzed_at IS NULL`:

```python title="news_hub/repository.py (фрагмент)"
    async def find_unanalyzed(self, limit: int) -> list[NewsRow]:
        stmt = select(NewsRow).where(NewsRow.analyzed_at.is_(None)).order_by(NewsRow.id).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def save_analysis(self, row: NewsRow, analysis: NewsAnalysis) -> datetime:
        """Записує аналіз у рядок новини; повертає час аналізу."""
        row.summary, row.ai_category, row.sentiment = analysis.summary, analysis.category, analysis.sentiment
        row.keywords = list(analysis.keywords)
        row.analyzed_at = analyzed_at = datetime.now(timezone.utc)
        await self._session.flush()
        return analyzed_at
```

## Зміна 2: кеш за хешем тексту { #cache }

База знає аналіз **рядка**. Але `DELETE /api/news` і новий збір дають нові рядки з новими `id` — а тексти ті самі. Для цього кеш у Redis за хешем **заголовка**:

```python title="news_hub/analysis.py (фрагмент)"
PROMPT_VERSION = 1          # змінили промпт чи схему → нова версія → старий кеш не читається


def text_hash(title: str) -> str:
    return hashlib.sha256(f"v{PROMPT_VERSION}:{title.strip()}".encode()).hexdigest()[:16]


class AnalysisCache:
    """Готовий аналіз за хешем тексту: той самий заголовок після DELETE і нового збору — без платного виклику."""

    TTL = 7 * 24 * 3600

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def get(self, title: str) -> NewsAnalysis | None:
        try:
            raw = await self._redis.get(f"llm:analysis:{text_hash(title)}")
        except RedisError:
            return None                               # кеш — прискорення, а не умова роботи
        try:
            return NewsAnalysis.model_validate_json(raw) if raw else None
        except ValidationError:                       # запис старого формату — просто промах кешу
            return None

    async def set(self, title: str, analysis: NewsAnalysis) -> None:
        try:
            await self._redis.set(f"llm:analysis:{text_hash(title)}", analysis.model_dump_json(), ex=self.TTL)
        except RedisError:
            logger.warning("кеш аналізу недоступний")
```

- **Ключ — хеш, а не сам заголовок.** SHA-256, перші 16 шістнадцяткових символів: коротко, однакової довжини, без пробілів і лапок у ключі.
- **`PROMPT_VERSION` у ключі.** Змінив промпт чи схему — збільш версію, і старі відповіді більше не читаються (тест `test_cache_key_depends_on_prompt_version`).
- **`title.strip()`** — `"  заголовок "` і `"заголовок"` дають один ключ.
- **Запис з кешу теж проходить `NewsAnalysis`.** Запис старого формату — просто промах, а не `500` (тест `test_broken_cache_entry_is_a_miss`).
- **Redis упав — кеш мовчки вимкнено.** Аналіз працює, лише без економії (тест `test_works_without_redis`).
- **TTL 7 днів** — заголовки старіють, і нескінченний кеш лише займав би пам'ять Redis.

Сам `analyze_news` спершу питає кеш, а після успішного аналізу записує в нього; `refresh=True` кеш не читає, але оновлює:

```python title="news_hub/analysis.py — analyze_news (фрагмент)"
    if cache and not refresh and (hit := await cache.get(title)):
        return AnalysisResult(hit, model="cache", cached=True)
    ...
    if cache:
        await cache.set(title, analysis)
    return AnalysisResult(analysis, model=reply.model, cached=False, input_tokens=tokens_in, output_tokens=tokens_out)
```

??? question "Подумай: `analyze_news` двічі з тим самим кешем, удруге — з пробілами навколо заголовка. Скільки викликів моделі і скільки токенів удруге?"
    ```text
    --- AnalysisCache: ключ — хеш тексту ---
    first: fake False 18 39
    second: cache True 0 0
    calls: 1 | keys: ['llm:analysis:c78716db3a20303d']
    ```

    Один виклик. Удруге — `cached=True`, `0` токенів: `strip()` звів обидва варіанти до одного ключа.

А якщо змінити версію промпту:

```text
--- PROMPT_VERSION у ключі ---
v1: c78716db3a20303d
v2: d6f503e618cc2853 | у кеші: None
```

Той самий заголовок — інший ключ, і старий запис не читається. Це не «очищення» кешу: старі записи просто доживуть свій TTL, ніким не прочитані.

## Три шари, від найдешевшого { #layers }

```python title="news_hub/api.py — analyze (фрагмент)"
    if row.analyzed_at is not None and not force:
        stored = NewsAnalysis.model_validate({"summary": row.summary, "category": row.ai_category,
                                              "sentiment": row.sentiment, "keywords": row.keywords or []})
        return AnalyzeOut(news_id=row.id, source="db", model=None, analyzed_at=row.analyzed_at, analysis=stored)
    result = await analyze_news(row.title, llm, AnalysisCache(redis), refresh=force)
    analyzed_at = await repo.save_analysis(row, result.analysis)
```

Покроково — три запити на той самий заголовок:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph R1 ["1. POST /api/news/1/analyze"]
        direction LR
        a1["analyzed_at<br>NULL"] --> a2["Redis llm:analysis:хеш<br>промах"] --> a3["GuardedLLM → модель<br>source = llm"] --> a4["save_analysis<br>+ cache.set на 7 днів"]
    end
    subgraph R2 ["2. той самий запит ще раз"]
        direction LR
        b1["analyzed_at є<br>і не force"] --> b2["source = db<br>0 токенів"]
    end
    subgraph R3 ["3. DELETE /api/news, новий збір, новий id"]
        direction LR
        c1["analyzed_at<br>NULL"] --> c2["Redis llm:analysis:хеш<br>є"] --> c3["source = cache<br>0 токенів"] --> c4["save_analysis<br>у новий рядок"]
    end
    R1 --> R2 --> R3

    class a1,c1,b1 decision
    class a2 step
    class a3 warning
    class a4,c4 step
    class b2,c2,c3 success
```

`?force=true` — аналізувати заново: перший шар пропущено, кеш не читається (`refresh=True`), новий результат перезаписує і рядок, і кеш.

## Результат { #result }

Через API — сервер кроку з `LLM_PROVIDER=fake`, SQLite після `alembic upgrade head`, Redis 7, знімок уже зібрано:

```text
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"llm","model":"fake","input_tokens":11,"output_tokens":24,"analyzed_at":"2026-12-16T11:10:29.635618Z","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ curl -X POST localhost:8000/api/news/1/analyze
{"news_id":1,"source":"db","model":null,"input_tokens":0,"output_tokens":0,"analyzed_at":"2026-12-16T11:10:29.635618","analysis":{"summary":"Реформа ЗСУ","category":"Інше","sentiment":"нейтральна","keywords":["реформа"]}}
$ redis-cli --scan --pattern 'llm:*'
llm:analysis:47de2101ec74c5e4
llm:analysis:437439a64783da76
llm:analysis:da984fa73d6af2aa
llm:analysis:e65ff22328aabb46
…
```

??? question "Подумай: чому в першій відповіді час закінчується на `Z`, а в другій — ні?"
    Перша відповідь віддає час, який щойно створив Python (`datetime.now(timezone.utc)`), друга — прочитаний з бази. SQLite не зберігає часовий пояс, і `DateTime(timezone=True)` повертає naive `datetime`, тож у JSON немає `Z`. На PostgreSQL обидві відповіді однакові. Та сама причина, чому `NewsOut` пише `datetime`, а не `AwareDatetime`, — [`AwareDatetime` і SQLite](../../02_typing_and_pydantic/special_types.md#aware-response).

Тест `test_same_title_after_rescrape_comes_from_cache` перевіряє третій шар: після `DELETE /api/news` і нової новини з тим самим заголовком відповідь має `source == "cache"`, а модель викликано лише раз.

## Скільки це коштує { #cost }

`LLMReply` несе вхідні й вихідні токени, відповідь API — теж (`input_tokens`, `output_tokens`). Вартість одного аналізу:

```text
вартість = input_tokens × ціна_входу + output_tokens × ціна_виходу      (ціни — за 1 млн токенів)
```

Ціни змінюються й різні для моделей — дивись [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) і [Anthropic pricing](https://platform.claude.com/docs/en/about-claude/pricing). У безкоштовного ключа Gemini головне обмеження — не гроші, а [запити за хвилину й за добу](https://ai.google.dev/gemini-api/docs/rate-limits). Що в `news_hub` тримає витрати:

| Механізм | Де |
|---|---|
| аналіз не повторюється: база → кеш → модель | `analyze`, `AnalysisCache` |
| одна повторна спроба, не цикл | `analyze_news` |
| стеля відповіді | `LLM_MAX_TOKENS=2048` |
| свій rate limit на аналіз: 10 за 60 с з адреси | `ANALYZE_RATE_LIMIT`, `middleware.py` |
| пакетний аналіз — по одній новині, зупинка на відкритому breaker | `run_analyze_job` |
| токени обох спроб рахуються | `AnalysisResult.input_tokens`, `output_tokens` |
| у кеш-відповіді й `source: db` — `0` токенів | `AnalyzeOut` |

## Свій rate limit для аналізу { #rate-limit }

Rate limit з кроку 4 захищав `POST /api/scrape*` (5 за 60 с). Аналіз дорожчий і часто частіший, тому в нього **свій** ліміт і свій лічильник:

```python title="news_hub/middleware.py (фрагмент)"
ANALYZE_RATE_LIMIT = int(os.getenv("ANALYZE_RATE_LIMIT", "10"))    # запитів до LLM за вікно


def limited_action(request: Request) -> str | None:
    """Яка «дорога» дія: scrape — завантаження сайту, analyze — виклик LLM; None — без ліміту."""
    path = request.url.path
    if request.method != "POST":
        return None
    if path.startswith("/api/scrape"):
        return "scrape"
    if path.endswith("/analyze") or path.startswith("/api/analyze"):
        return "analyze"
    return None
```

??? question "Подумай: за останню хвилину з адреси вже було три запити на аналіз (два `analyze` і один `analyze/jobs`). Скільки з наступних 11 пройдуть? І чи пройде після цього збір?"
    Сім. Ліміт — 10 на вікно для **всіх** запитів аналізу з адреси, і три вже витрачено. Запуск на тому самому сервері:

    ```text
    200 200 200 200 200 200 200 429 429 429 429
    HTTP/1.1 429 Too Many Requests
    retry-after: 54
    {"detail":"забагато запитів: 10 за 60 с; спробуй через 54 с"}
    scrape: 200
    ```

    Збір проходить: ключі в Redis окремі — `rate:analyze:127.0.0.1` і `rate:scrape:127.0.0.1`. Вичерпаний ліміт аналізу не заважає збору.

Ліміт рахує й запити, що закінчились `503` «LLM не налаштовано»: middleware спрацьовує раніше за ендпоінт (у відповіді з [розділу 1](llm_client.md#result) видно `x-ratelimit-remaining: 9`).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| кеш за `id` новини | той самий заголовок після нового збору — новий платний виклик | ключ — хеш тексту |
| змінити промпт без `PROMPT_VERSION` | кеш віддає відповіді на старий промпт | версія в ключі |
| нові колонки `NOT NULL` з типовим значенням | «вигадані» аналізи в старих рядках | `nullable`, `NULL` = ще не аналізували |
| кеш як умова роботи | Redis упав → аналіз упав | `RedisError` → промах |
| спільний rate limit для збору й аналізу | аналіз «з'їдає» ліміт збору | окремий ключ `rate:analyze:…` |

## Правило { #rule }

!!! tip "Правило"
    Платну відповідь зберігай там, де її шукатимеш: результат — у рядку даних, а за хешем вхідного тексту — у кеші з версією промпту в ключі. Перш ніж викликати модель, пройди шари від найдешевшого: база → кеш → модель. Кожен виклик звітує токени, а дорогий ендпоінт має власний rate limit.

## Підсумок { #summary }

1. **Результат — у рядку новини:** п'ять `nullable`-колонок, `NULL` = ще не аналізували, індекси під фільтри.
2. **Кеш — за хешем тексту** з `PROMPT_VERSION`; TTL 7 днів; Redis упав — просто промах.
3. **Три шари:** `db` (0 токенів) → `cache` (0 токенів) → `llm`.
4. **Свій rate limit:** 10 запитів аналізу за 60 с з адреси, окремо від збору.

## Перевір себе { #check }

1. Чому кеш аналізу — за хешем тексту, а не за `id`?
2. Ти змінив `SYSTEM_PROMPT`, а `PROMPT_VERSION` лишив `1`. Що станеться?
3. Що поверне `analyze` для новини, яку вже аналізували, без `force`? Скільки токенів?
4. Redis недоступний. Що буде з аналізом?

??? success "Відповіді"

    1. Після `DELETE /api/news` і нового збору ті самі тексти отримують нові `id`; кеш за текстом їх упізнає.
    2. Для заголовків, які вже є в кеші, повертатимуться відповіді на старий промпт, аж до кінця TTL.
    3. `source: "db"`, `model: null`, `0` токенів — дані з рядка, модель не викликається.
    4. Кеш мовчки вимикається (`RedisError` → промах), breaker пропускає виклики; аналіз працює, але без економії й захисту.

**Далі:** [Як тестувати LLM у FastAPI без платних запитів](endpoints_and_tests.md) — як усе це виходить в API і як тестується без жодного платного виклику.
