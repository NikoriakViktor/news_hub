---
title: "FastAPI: довга задача у фоні та її статус через 202"
description: "Як не тримати клієнта під час довгої задачі у FastAPI: відповідь 202 з job_id, BackgroundTasks, статус у Redis, опитування і помилки у фоні."
---

# FastAPI: довга задача у фоні та її статус через 202

**Коротко.** Якщо робота триває довго, відповідай одразу `202 Accepted` з `job_id`, а саму роботу запусти через `BackgroundTasks`. Статус зберігай у Redis, і клієнт перевірятиме його окремим запитом. Фонова задача має відкрити власну сесію бази: сесія запиту на той час уже закрита.

> Крок 4 · розділ 4 з 4. Код: [`news_hub/jobs.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/jobs.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py).
> Теорія: [Частина VI. Middleware, кеш і фонові задачі](../../06_middleware_cache_jobs/README.md).

> **Що ти винесеш з цього розділу.** Ти навчишся не тримати клієнта, поки триває довга робота: відповідати одразу `202 Accepted` з номером задачі, а саму роботу робити після відповіді через `BackgroundTasks`. Ти збережеш статус задачі в Redis з TTL і побачиш, як клієнт його **опитує**. А ще зрозумієш, чому фонова задача не може брати нічого з запиту — ні сесію бази, ні `Request`, — і чому помилка у фоні має ставати статусом, а не тихо зникати.

## Історія: «крутилка» замість новин { #task }

Користувач відкриває сторінку агрегатора й натискає «Оновити новини». Сторінка надсилає `POST /api/scrape` з живим збором і чекає відповіді. Минає секунда, п'ять, десять. На екрані крутиться значок завантаження. Користувач не розуміє, чи щось відбувається, і натискає кнопку ще раз.

Живий збір — сім сторінок rbc.ua з тайм-аутом 15 с кожна (крок 2). Тримати HTTP-запит відкритим стільки часу погано: клієнт може відвалитись за тайм-аутом, проксі — обірвати з'єднання, а користувач бота чи сторінки бачить «крутилку».

**Тайм-аут** — найбільший час, який хтось готовий чекати. Він є в браузера, в HTTP-бібліотеки бота, у проксі перед сервером. Якщо відповідь не встигла, з'єднання обривається — навіть якщо сервер от-от закінчив би.

Треба **відповісти одразу** («прийнято»), збирати після відповіді, а результат віддавати окремим запитом.

??? question "Подумай: сервер відповів «прийнято» і почав збирати. Через хвилину клієнт хоче дізнатися, чим скінчилось. Що для цього потрібно?"
    Дві речі:

    1. **Номер задачі.** Клієнт має якось сказати, про **яку** задачу питає. Цей номер сервер віддає разом з «прийнято».
    2. **Місце, де лежить статус.** Сервер має десь записувати «збираю», «готово, 168 новин» чи «помилка». Відповідь уже відправлено, тож статус живе окремо від запиту.

    Клієнт періодично питає: «як там задача номер такий?». Це називають **опитуванням** (polling).

## Ідея: квитанція з майстерні { #idea }

!!! tip "Інтерактивна схема"
    [Фоновий збір: 202, статус задачі в Redis, done / failed](../../interactive/background_jobs_flow.html){ target=_blank }

Уяви майстерню з ремонту взуття. Ти приносиш черевики. Майстер не просить тебе стояти біля прилавку дві години. Він бере черевики, дає **квитанцію з номером** і каже: «Заходьте, питайте за номером».

Ти йдеш у справах. Час від часу заходиш і питаєш: «Квитанція 1619, готово?». Тобі відповідають: «прийнято», «у роботі» або «готово». А якщо підошву відновити неможливо, тобі так і скажуть: «не вийшло, ось чому». Квитанції майстерня зберігає не вічно: через місяць незабрані записи викидають.

| У майстерні | У News Hub |
|---|---|
| «приймаємо, приходьте пізніше» | відповідь `202 Accepted` |
| номер квитанції | `job_id` |
| запис у журналі майстерні | hash `job:<id>` у Redis |
| «прийнято» / «у роботі» / «готово» / «не вийшло» | `queued` / `running` / `done` / `failed` |
| заходити й питати за номером | `GET /api/scrape/jobs/{job_id}` — опитування |
| записи викидають через місяць | TTL статусу — доба |
| майстер працює, коли клієнт уже пішов | `BackgroundTasks` — робота після відповіді |

**`202 Accepted`** — код HTTP «запит прийнято до обробки, але обробку ще не завершено». Він чесно каже: результату поки немає.

**`BackgroundTasks`** — механізм FastAPI: функції, додані до нього в ендпоінті, виконуються в тому самому процесі сервера **після** того, як відповідь відправлено клієнту.

??? question "Подумай: майстер працює над черевиками, коли тебе вже немає в майстерні. Чого він **не може** зробити в цей час?"
    Він не може нічого спитати в тебе чи взяти з твоїх рук: тебе вже немає. Усе потрібне він мав отримати, поки ти стояв біля прилавку, або дістати сам.

    Із задачею так само. Коли вона починається, запит уже завершено, і все, що жило «в межах запиту», закрито. Зокрема — сесію бази. Задача має відкрити свою.

## Зміна 1: спільний `collect` { #collect }

Звідки брати сирі новини (знімок чи сайт, разом чи по черзі) тепер потрібно у двох місцях: у звичайному `POST /api/scrape` і у фоновій задачі. Цю частину винесено з ендпоінта в окрему функцію:

```python title="news_hub/api.py (фрагмент)"
ScrapersDep = Annotated[dict[str, Scraper], Depends(get_scrapers)]


async def collect(request: ScrapeRequest, scrapers: dict[str, Scraper]) -> ScrapeOutcome:
    """Знімок або сторінки сайту → сирі новини (спільне для POST /api/scrape і фонового збору)."""
    if request.source == "snapshot":
        return ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    pages = [str(url) for url in request.pages] if request.pages else None
    return await scrapers[request.mode](pages)


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC,
          responses={429: SCRAPE_TOO_MANY})
async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    outcome = await collect(request, scrapers)
    ...
```

- `source == "snapshot"` — новини з файлу-знімка, без мережі.
- Інакше — живий збір скрапером: `async` (усі сторінки разом) або `sequential` (по черзі).
- `ScrapersDep` — словник скраперів через залежність, щоб тести могли підставити фейковий.

`POST /api/scrape` працює як і раніше: синхронний збір лишився для тих, кому потрібен повний звіт одразу.

## Зміна 2: `202 Accepted` і `BackgroundTasks` { #endpoint }

Тепер новий ендпоінт. Він створює запис задачі, ставить роботу «на потім» і одразу відповідає:

```python title="news_hub/api.py (фрагмент)"
@app.post("/api/scrape/jobs", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["scrape"],
          summary="Зібрати новини у фоні", description=START_SCRAPE_JOB_DOC, responses={429: SCRAPE_TOO_MANY})
async def start_scrape_job(request: ScrapeRequest, background: BackgroundTasks, redis: RedisDep,
                           scrapers: ScrapersDep,
                           session_factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
                           ) -> JobStatus:
    """Відповідає одразу `202` з job_id; збір іде після відповіді. Статус — GET /api/scrape/jobs/{job_id}."""
    job = await JobStore(redis).create(request.source, request.mode)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(request, scrapers), redis, session_factory)
    return job


@app.get("/api/scrape/jobs/{job_id}", response_model=JobStatus, tags=["scrape"], summary="Статус фонового збору",
         description=SCRAPE_JOB_DOC, responses={404: SCRAPE_JOB_NOT_FOUND})
async def get_scrape_job(job_id: Annotated[str, Path(description="job_id з відповіді POST /api/scrape/jobs")],
                         redis: RedisDep) -> JobStatus:
    job = await JobStore(redis).get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі {job_id} немає")
    return job
```

Рядок за рядком у `start_scrape_job`:

1. `JobStore(redis).create(...)` — завести «квитанцію»: запис зі статусом `queued` і новим `job_id`.
2. `background.add_task(...)` — записати, що зробити **після** відповіді. Зараз нічого не виконується.
3. `return job` — відповідь `202` з квитанцією. Лише після її відправлення FastAPI запустить задачу.

`get_scrape_job` — звичайне читання: знайти запис за `job_id` або `404`.

| Запис | Що означає |
|---|---|
| `status_code=202` | `202 Accepted` — «прийнято до роботи», а **не** «готово». Результату у відповіді ще немає, є лише `job_id` |
| `background: BackgroundTasks` | FastAPI підставляє об'єкт сам; усе, що в нього додано, виконується **після** того, як відповідь відправлено |
| `add_task(func, *args)` | функція й аргументи; викликати її зараз не можна — лише передати |
| `lambda: collect(request, scrapers)` | що зібрати, передано як функцію без аргументів: задача викличе її, коли настане її час |
| `get_session_factory` | фабрика сесій бази для задачі — залежність, щоб тести підставили тестову базу |

??? question "Подумай: чому в задачу передають `session_factory`, а не готову сесію з `get_db`, як в інші ендпоінти?"
    Бо сесія з `get_db` живе рівно стільки, скільки запит. З кроку 3 ти знаєш: COMMIT і закриття сесії відбуваються **до** відповіді. А задача починається **після** відповіді — сесія вже закрита.

    **Фабрика сесій** — це не сесія, а «вміння створити сесію». Задача викличе її сама, коли почне роботу, і отримає свіжу сесію з власною транзакцією.

```python title="news_hub/api.py (фрагмент)"
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Для фонових задач: у них своя сесія (тести підміняють на тестову базу)."""
    return SessionFactory
```

`SessionFactory` — та сама фабрика, з якої `get_db` відкриває сесії запитів. Але отримана через залежність її можна підмінити в тестах на фабрику тестової бази.

## Зміна 3: статус задачі в Redis { #job-store }

Де зберігати «журнал квитанцій»? Статус потрібен недовго, читають його часто, а губити його не страшно — це не новини. Це рівно те, для чого добре підходить Redis.

```python title="news_hub/jobs.py (фрагмент)"
JOB_TTL = 24 * 3600


class JobStatus(BaseModel):
    job_id: str = Field(description="id задачі: для GET …/jobs/{job_id}", examples=["3f2a9c1b7d4e"])
    status: Literal["queued", "running", "done", "failed"] = Field(
        description="queued — у черзі; running — виконується; done — готово; failed — помилка (див. error)")
    source: str = Field(description="live або snapshot")
    mode: str = Field(description="async або sequential")
    news_found: int = Field(default=0, description="скільки новин знайдено")
    news_saved: int = Field(default=0, description="нових новин збережено")
    error: str | None = Field(default=None, description="що пішло не так (лише для failed)")
    created_at: str = Field(description="коли задачу створено, UTC ISO 8601")
    finished_at: str | None = Field(default=None, description="коли задача закінчилась; null — ще працює")


class JobStore:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def create(self, source: str, mode: str) -> JobStatus:
        job = JobStatus(job_id=uuid.uuid4().hex[:12], status="queued", source=source, mode=mode, created_at=_now())
        await self._save(job.job_id, job.model_dump(exclude_none=True))
        return job

    async def update(self, job_id: str, **fields: str | int) -> None:
        await self._save(job_id, fields)

    async def get(self, job_id: str) -> JobStatus | None:
        data = await self._redis.hgetall(f"job:{job_id}")
        return JobStatus.model_validate(data) if data else None

    async def _save(self, job_id: str, fields: Mapping[str, object]) -> None:
        key = f"job:{job_id}"
        async with self._redis.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping={name: str(value) for name, value in fields.items()})
            pipe.expire(key, JOB_TTL)
            await pipe.execute()
```

По частинах:

- `JobStatus` — модель Pydantic: які поля має статус. `Literal[...]` дозволяє лише чотири значення `status`.
- `create` — новий `job_id` (перші 12 символів випадкового UUID — унікального ідентифікатора), статус `queued`, час створення.
- `update` — змінити лише передані поля, наприклад `status="running"`.
- `get` — прочитати всі поля (`HGETALL`) і перетворити на `JobStatus`; ключа немає — `None`.
- `_save` — `HSET` і `EXPIRE` однією транзакцією, як лічильник у [rate limit](rate_limit.md#limiter).

**Hash** — тип даних Redis: один ключ, а в ньому кілька пар «поле → значення», як маленький словник. `HSET` записує поля, `HGETALL` повертає всі.

- **Hash** `job:<id>` — один ключ Redis із полями (`status`, `news_found`, …). `HSET` оновлює лише передані поля, тому `update(job_id, status="running")` не стирає решту.
- **TTL на добу**, оновлюється з кожним записом. Статус — для зручності клієнта, а не архів; через добу ключ зникає, і `GET` дасть `404`. Типовий стартовий код тримав статуси задач у колекції основної бази поруч із новинами — їх доводилося б прибирати вручну.
- **У hash усе — рядки.** `str(value)` при записі; при читанні `JobStatus.model_validate` перетворює `'168'` назад на `168`. Поля `None` не записуються (`exclude_none=True`), і при читанні отримують значення за замовчуванням.

??? question "Подумай: чому статус задачі не тримають у змінній Python, наприклад у словнику `jobs = {}` на рівні модуля?"
    Бо процесів сервера може бути кілька. Запит `POST /api/scrape/jobs` прийме один процес і запише статус у **свій** словник. А `GET /api/scrape/jobs/{job_id}` може потрапити в інший процес — і там такої задачі немає: `404`. Те саме станеться після перезапуску: словник порожній.

    Redis — спільний для всіх процесів, тож статус бачать усі.

## Зміна 4: сама задача { #run-job }

Тепер функція, яку FastAPI запустить після відповіді:

```python title="news_hub/jobs.py (фрагмент)"
async def run_scrape_job(job_id: str, collect: Callable[[], Awaitable[ScrapeOutcome]], redis: Redis,
                         session_factory: async_sessionmaker[AsyncSession]) -> None:
    """Виконується ПІСЛЯ відповіді клієнту (BackgroundTasks)."""
    jobs = JobStore(redis)
    await jobs.update(job_id, status="running")
    try:
        outcome = await collect()
        valid, _ = validate_news(outcome.news)
        async with session_factory() as session:          # своя сесія: сесія запиту вже закрита
            saved = await NewsRepository(session).add_many(valid)
            await session.commit()
        await NewsCache(redis).invalidate()                # після COMMIT
        await jobs.update(job_id, status="done", news_found=len(outcome.news), news_saved=saved,
                          finished_at=_now())
    except Exception as error:                             # задачу ніхто не чекає — фіксуємо помилку в статусі
        logger.exception("scrape job %s failed", job_id)
        await jobs.update(job_id, status="failed", error=f"{type(error).__name__}: {error}", finished_at=_now())
```

Рядок за рядком:

1. `status="running"` — квитанція «у роботі».
2. `await collect()` — зібрати сирі новини (знімок або сайт).
3. `validate_news` — та сама перевірка `NewsItem`, що й у звичайному зборі.
4. `async with session_factory() as session` — **своя** сесія, `add_many`, свій `commit()`.
5. `NewsCache(redis).invalidate()` — нова версія кешу, **після** COMMIT ([кеш](cache.md#commit)).
6. `status="done"` і лічильники.
7. Будь-який виняток — повний traceback у журнал і статус `failed` з текстом помилки.

??? question "Подумай: чому тут потрібен `except Exception`, хоча в звичайних ендпоінтах ми винятки не ловимо — FastAPI сам перетворює їх на `500`?"
    У звичайному ендпоінті клієнт **чекає** відповіді, і `500` — це і є його новина про помилку. У фоні клієнт уже отримав `202` і пішов. Якщо виняток вилетить із задачі, сервер запише його в журнал — і все. Статус лишиться `running` назавжди (до TTL), а клієнт опитуватиме його без кінця.

    Тому задача сама ловить помилку й перетворює її на статус `failed`: так клієнт дізнається, що сталося.

- **Своя сесія бази.** Сесія запиту (`get_db`) закривається разом із запитом — ще до того, як почнеться фонова задача. Що буде, якщо все ж передати в задачу репозиторій запиту, — [«Знайди помилку» в контрольній точці](checkpoint.md#find-bug).
- **Свій COMMIT і своя інвалідація кешу.** Middleware `invalidate_cache` для `POST /api/scrape/jobs` не спрацьовує: на момент відповіді в базі ще нічого не змінилось. Версію кешу збільшує сама задача — після свого COMMIT.
- **Помилка не губиться.** У фоні виняток ніхто не побачить: клієнт уже отримав `202`. Тому `except Exception` записує в журнал повний traceback (`logger.exception`) і робить статус `failed` з текстом помилки.

**Traceback** — повний ланцюжок викликів, на якому стався виняток: які файли й рядки виконувались. Його пише `logger.exception`, і саме він потрібен розробнику, щоб знайти причину.

Стани задачі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph J1 ["1. POST /api/scrape/jobs — у запиті"]
        direction LR
        q1["JobStore.create<br>status = queued"] --> q2["202 + job_id"]
    end
    subgraph J2 ["2. після відповіді — run_scrape_job"]
        direction LR
        r1["status = running"] --> r2["collect()"] --> r3{"виняток?"}
    end
    subgraph J3 ["3a. успіх"]
        direction LR
        d1["своя сесія<br>add_many + COMMIT"] --> d2["INCR news:version"] --> d3["status = done<br>news_found, news_saved"]
    end
    subgraph J4 ["3b. помилка"]
        direction LR
        f1["logger.exception"] --> f2["status = failed<br>error = текст"]
    end
    J1 --> J2
    J2 -- ні --> J3
    J2 -- так --> J4

    class q1,r1,r2,d1,d2,f1 step
    class q2 warning
    class r3 decision
    class d3 success
    class f2 error
```

## Як це виглядає в часі { #sequence }

Клієнт, FastAPI, Redis, задача й база — хто кому що каже і в якому порядку:

```mermaid
sequenceDiagram
    participant C as Клієнт
    participant F as FastAPI
    participant R as Redis
    participant T as run_scrape_job
    participant DB as База

    C->>F: POST /api/scrape/jobs {"source": "snapshot"}
    F->>R: HSET job:1619d39abaab status=queued, EXPIRE 86400
    F-->>C: 202 {"job_id": "1619d39abaab", "status": "queued"}
    F->>T: після відповіді
    T->>R: HSET status=running
    C->>F: GET /api/scrape/jobs/1619d39abaab
    F-->>C: 200 {"status": "running"}
    T->>DB: своя сесія: INSERT … + COMMIT
    T->>R: INCR news:version
    T->>R: HSET status=done, news_saved=168
    C->>F: GET /api/scrape/jobs/1619d39abaab
    F-->>C: 200 {"status": "done", "news_saved": 168}
```

Зверни увагу: `202` клієнт отримує **до** того, як задача взагалі почалася. Між ним і `done` клієнт може робити що завгодно — і питати статус стільки разів, скільки треба.

## Результат: `202`, опитування, `done` { #result }

Клієнт **опитує** статус (polling), поки задача не завершиться. Сервер кроку з Redis 7; лічильник ліміту з [попереднього розділу](rate_limit.md) скинуто, базу очищено:

```python
import time

api.delete("/api/news")
job = api.post("/api/scrape/jobs", json={"source": "snapshot"})
print(job.status_code, job.json())
job_id = job.json()["job_id"]

seen = []
while (state := api.get(f"/api/scrape/jobs/{job_id}").json())["status"] in ("queued", "running"):
    seen.append(state["status"])
    time.sleep(0.05)
print("поки чекали:", sorted(set(seen)))
print(state)
print("у базі:", api.get("/api/news/count").json())
```

- `api.delete("/api/news")` — очистити базу, щоб усі 168 новин були новими.
- Цикл `while` питає статус кожні 50 мс, поки він `queued` або `running`, і запам'ятовує, що бачив.

??? question "Подумай: який статус буде в самій відповіді `202`? І чи встигнемо ми побачити `running`?"
    ```text
    202 {'job_id': '1619d39abaab', 'status': 'queued', 'source': 'snapshot', 'mode': 'async', 'news_found': 0, 'news_saved': 0, 'error': None, 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': None}
    поки чекали: ['running']
    {'job_id': '1619d39abaab', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': 168, 'news_saved': 168, 'error': None, 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': '2026-11-11T21:09:58+00:00'}
    у базі: {'count': 168}
    ```

    У відповіді `202` — `queued`: задача ще не почалася. Опитування встигло побачити `running`, а потім — `done` зі 168 збереженими новинами.

Що встигнемо побачити до завершення — `queued`, `running` чи нічого — залежить від швидкості машини: збір зі знімка триває частки секунди. У журналі сервера `POST /api/scrape/jobs → 202 6.9 ms` — клієнт не чекав на збір.

Сам hash у Redis і невідома задача:

```python
import redis as redis_sync

store = redis_sync.Redis(decode_responses=True)
print(store.hgetall(f"job:{job_id}"), "TTL", store.ttl(f"job:{job_id}"))
response = api.get("/api/scrape/jobs/nope")
print(response.status_code, response.json())
```

??? question "Подумай: чим hash у Redis відрізнятиметься від відповіді API для тієї самої задачі?"
    ```text
    {'job_id': '1619d39abaab', 'status': 'done', 'source': 'snapshot', 'mode': 'async', 'news_found': '168', 'news_saved': '168', 'created_at': '2026-11-11T21:09:58+00:00', 'finished_at': '2026-11-11T21:09:58+00:00'} TTL 86400
    404 {'detail': 'задачі nope немає'}
    ```

    Числа в hash — рядки, а поля `error` немає зовсім.

У hash числа — рядки (`'168'`), поля `error` немає зовсім; у відповіді API — `168` і `None`: це зробила модель `JobStatus`.

Повторний запуск 2026-12-10 на Redis 7 і FastAPI 0.166 дав ті самі рядки; відрізнялися лише `job_id` і час.

## Результат: помилка стає статусом { #failure }

Скрапер, що падає (як у тесті `test_background_job_failure_is_recorded`), через `TestClient` і `fakeredis`:

```python
async def broken(pages: list[str] | None) -> ScrapeOutcome:
    raise ConnectionError("rbc.ua не відповідає")


with TestClient(app) as client:
    app.dependency_overrides[get_scrapers] = lambda: {"async": broken, "sequential": broken}
    started = client.post("/api/scrape/jobs", json={})
    print(started.status_code, started.json()["status"])
    job = client.get(f"/api/scrape/jobs/{started.json()['job_id']}").json()
    print({key: job[key] for key in ("status", "news_found", "error")})
    app.dependency_overrides.clear()
```

- `broken` — фейковий скрапер, що завжди кидає `ConnectionError`.
- `dependency_overrides[get_scrapers]` — підмінити справжні скрапери на зламаний.
- `json={}` — тіло без `source`: значення за замовчуванням — живий збір, тобто саме `broken`.

??? question "Подумай: який код отримає клієнт на `POST`? І що буде в статусі?"
    ```text
    202 queued
    {'status': 'failed', 'news_found': 0, 'error': 'ConnectionError: rbc.ua не відповідає'}
    ```

    Клієнт отримав `202`: на момент відповіді ніхто ще не знав, що збір упаде. Але статус розповідає, що сталося, — тип помилки й текст.

А в журналі — повний traceback для розробника:

```text
21:10:21 ERROR news_hub: scrape job f9215257a4d0 failed
Traceback (most recent call last):
  File ".../news_hub/jobs.py", line 77, in run_scrape_job
    outcome = await collect()
...
ConnectionError: rbc.ua не відповідає
```

Повторний запуск 2026-12-10 дав ті самі два рядки відповіді й той самий початок і кінець traceback.

!!! note "`TestClient` чекає на фонові задачі"
    `TestClient` повертає відповідь лише тоді, коли застосунок повністю завершив обробку запиту — разом із фоновими задачами. Тому в тестах статус одразу `done` чи `failed`, а `queued`/`running` видно лише на справжньому сервері. Звідси коментар у `test_background_job_done`: «TestClient виконує задачу до повернення».

## Межі `BackgroundTasks` { #limits }

`BackgroundTasks` — найпростіший спосіб робити роботу після відповіді. Але простота має ціну.

??? question "Подумай: задача збирає новини, і саме в цей момент сервер перезапускають (оновили код). Що станеться із задачею і її статусом?"
    Задача зникне разом із процесом: вона жила в його пам'яті, і більше її ніхто не запустить. А статус у Redis лишиться таким, яким був, — `running`. Клієнт бачитиме `running`, доки TTL (доба) не прибере ключ.

`BackgroundTasks` виконуються **в тому самому процесі**, що й сервер, після відповіді:

| Що | Наслідок |
|---|---|
| процес перезапустився посеред збору | задача пропала; статус назавжди лишиться `running` (поки добу не прибере TTL) |
| кілька процесів uvicorn | задачу виконує той процес, що прийняв запит; статус у Redis спільний для всіх |
| важка задача на CPU | займає процес сервера |
| повторні спроби, розклад, черга | нічого цього немає |

Для надійних черг беруть окремий процес-worker і чергу в Redis (Celery, RQ, arq): задача переживає перезапуск сервера, її можна повторити. Для «зібрати зараз і подивитись статус» агрегатору `BackgroundTasks` досить.

**Черга задач** — окремий список задач (наприклад, у Redis), який розбирають окремі процеси-**воркери** (worker — «робітник»). Сервер лише кладе задачу в чергу; якщо воркер упаде, задача лишиться в черзі й її візьме інший.

## Пастки { #mistakes }

Кожна пастка — порушене правило фонової задачі. Спробуй передбачити наслідок.

### Справа 1: сесія запиту у фоні { #case-request-session }

Хтось вирішив не морочитися з фабрикою і передав у задачу репозиторій ендпоінта: `background.add_task(run_job, repo)`, де `repo` отримано через `RepoDep`.

??? question "Подумай: коли задача почне писати новини через цей `repo`, у якому стані буде його сесія?"
    Сесія вже **закрита**: `get_db` з `scope="function"` зробив COMMIT і закрив її ще до відповіді, а задача почалася після. Закриту `AsyncSession` можна використати знову: вона тихо відкриє **нову** транзакцію, і `INSERT` навіть виконається. Але COMMIT цієї транзакції вже не зробить ніхто — `get_db` давно завершився. Жодного винятку: задача звітує «збережено», а в базі порожньо. Повний розбір із запуском — вправа [«Знайди помилку» в контрольній точці](checkpoint.md#find-bug).

    **Правило:** фонова задача не бере нічого з часом життя запиту. Вона відкриває свою сесію через `session_factory()` і сама робить COMMIT.

### Справа 2: функцію викликали замість передати { #case-call }

В ендпоінті написали `background.add_task(run_scrape_job(job.job_id, ...))` — з дужками, тобто **викликали** функцію і передали результат.

??? question "Подумай: `run_scrape_job` — `async def`. Що отримає `add_task` і що побачить клієнт?"
    Виклик `async def` не виконує функцію, а лише створює **корутину** — об'єкт «робота, яку ще треба запустити через `await`». `add_task` отримає корутину замість функції. Перевіримо на маленькому застосунку:

    ```python
    from fastapi import BackgroundTasks, FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    done: list[str] = []


    async def job(name: str) -> None:
        done.append(name)


    @app.post("/right", status_code=202)
    async def right(background: BackgroundTasks) -> dict[str, str]:
        background.add_task(job, "right")          # функція й аргументи окремо
        return {"status": "queued"}


    @app.post("/wrong", status_code=202)
    async def wrong(background: BackgroundTasks) -> dict[str, str]:
        background.add_task(job("wrong"))          # виклик: передали корутину, а не функцію
        return {"status": "queued"}


    client = TestClient(app, raise_server_exceptions=False)
    print("right:", client.post("/right").status_code, done)
    print("wrong:", client.post("/wrong").status_code, done)
    ```

    ```text
    right: 202 ['right']
    wrong: 202 ['right']
    sys:1: RuntimeWarning: coroutine 'job' was never awaited
    ```

    Обидва запити отримали `202`, але друга задача так і не виконалась: у `done` лише `'right'`. Помилка сталася вже після відповіді, коли FastAPI спробував запустити «задачу». З `raise_server_exceptions=True` видно й сам виняток:

    ```text
    TypeError: the first argument must be callable
    ```

    Клієнт про це не дізнається ніколи. (FastAPI 0.166, Starlette 1.10.)

    **Правило:** в `add_task` передають **функцію й аргументи окремо**: `add_task(func, arg1, arg2)`. Тому в News Hub «що зібрати» передано як `lambda: collect(...)` — функцію, яку задача викличе сама.

### Справа 3: задача без `try/except` { #case-no-except }

Хтось прибрав `try/except` з `run_scrape_job`: «FastAPI ж сам обробляє винятки».

??? question "Подумай: rbc.ua не відповідає, `collect()` кидає `ConnectionError`. Що побачить клієнт, який опитує статус?"
    `running` — назавжди (до TTL). Статус `running` встановлено до `collect()`, а до `failed` справа не дійде. Виняток потрапить лише в журнал сервера. Клієнт опитуватиме статус, доки не здасться, і так і не дізнається, що збір упав.

    **Правило:** у фоні помилку ловить сама задача й записує в статус (`failed` + текст), а traceback — у журнал.

### Справа 4: інвалідація кешу лише в middleware { #case-no-invalidate }

Хтось прибрав `await NewsCache(redis).invalidate()` із задачі: «middleware `invalidate_cache` і так збільшує версію після кожного `POST`».

??? question "Подумай: задача зберегла 168 новин. Що покаже `GET /api/news` у наступну хвилину?"
    Стару стрічку з кешу. Middleware бачить `POST /api/scrape/jobs`, але цей шлях не входить у його умову, і правильно: на момент відповіді `202` в базі ще нічого не змінилось. Тож після збору версію не збільшить ніхто, і нові новини з'являться лише тоді, коли TTL прибере старі записи.

    **Правило:** хто робить COMMIT, той і збільшує версію кешу — після COMMIT.

### Усі пастки разом { #mistakes-summary }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| передати в задачу сесію чи репозиторій запиту | сесія вже закрита, дані не зберігаються | своя сесія через `session_factory()`, свій COMMIT |
| `add_task(func(...))` замість `add_task(func, ...)` | клієнт отримав `202`, задача не виконалась | функція й аргументи окремо |
| задача без `try/except` | статус назавжди `running`, клієнт нічого не знає | `except Exception` → `failed` + `logger.exception` |
| не інвалідувати кеш у задачі | до 60 с стара стрічка після збору | `invalidate()` після COMMIT задачі |
| статус у змінній процесу | інший процес чи перезапуск → `404` | статус у Redis з TTL |
| `BackgroundTasks` для задач, які не можна загубити | перезапуск — задача зникла | черга з окремими воркерами |

## Підсумок і правило { #rule }

1. **Довга робота — у фон:** ендпоінт відповідає `202 Accepted` з `job_id`, а роботу виконує `BackgroundTasks` після відповіді.
2. **Статус — окремо від запиту:** hash `job:<id>` у Redis з TTL на добу; клієнт **опитує** `GET /api/scrape/jobs/{job_id}`.
3. **Задача живе довше за запит:** вона не бере сесію бази чи `Request` з запиту, а відкриває свою сесію, сама робить COMMIT і сама збільшує версію кешу.
4. **Помилка у фоні стає статусом** `failed` з текстом, а traceback — у журнал.
5. **`BackgroundTasks` — у тому самому процесі:** перезапуск губить задачу. Для надійності потрібна черга з воркерами.

!!! tip "Правило"
    Довгу роботу — у фон: відповідай `202` з id задачі, статус тримай окремо (тут — hash у Redis з TTL), клієнт опитує. Фонова задача живе довше за запит, тож не бере в нього нічого з часом життя запиту — сесію бази, `Request`: створює свої ресурси, сама робить COMMIT, а помилку записує в статус.

## Перевір себе { #questions }

1. Чим `202 Accepted` відрізняється від `200 OK` і `201 Created`?
2. Чому в тестах статус задачі одразу `done`, а на справжньому сервері можна побачити `running`?
3. Через добу клієнт питає статус своєї задачі. Що він отримає і чому?
4. Чому `POST /api/scrape/jobs` теж підпадає під rate limit, хоча відповідає за мілісекунди?
5. Сервер працює в чотирьох процесах uvicorn. Запит `POST` прийняв процес 1, а `GET` статусу — процес 3. Чи знайде процес 3 задачу?

??? success "Відповіді"

    1. `200` і `201` кажуть, що роботу зроблено (`201` — створено ресурс). `202` — лише «прийнято до роботи»: результату ще немає, є номер задачі.
    2. `TestClient` повертає відповідь лише після того, як завершилися й фонові задачі. Справжній сервер відправляє відповідь одразу, а задачу виконує потім.
    3. `404`: TTL статусу — доба, ключ `job:<id>` уже зник. Статус — для зручності, а не архів.
    4. Бо швидка лише відповідь, а сам збір іде у фоні й так само завантажує сім сторінок. Тому обидва шляхи ділять один лічильник `rate:scrape:…`.
    5. Так: статус лежить у Redis, спільному для всіх процесів. А саму задачу виконує процес 1 — той, що прийняв `POST`.

## Що далі { #next }

Агрегатор тепер не ходить у базу за кожною стрічкою, не дає смикати збір без меж і не тримає клієнта, поки збір триває. Час перевірити, що все це справді працює разом, і попрактикуватися самостійно.

**Далі:** [Контрольна точка](checkpoint.md).

Як `BackgroundTasks` працює всередині, що буде при перезапуску і коли потрібна справжня черга — у [Частині VI: фонові задачі й черги](../../06_middleware_cache_jobs/background_jobs.md).

**Офіційна документація:** [Background Tasks](https://fastapi.tiangolo.com/uk/tutorial/background-tasks/) — робота після відповіді; [Response Status Code](https://fastapi.tiangolo.com/uk/tutorial/response-status-code/) — який код повернути.
