"""HTTP API агрегатора: FastAPI поверх парсера й моделі з кроку 2.

Крок 2: ядро `app/main.py` прототипу (`/api/news`, `/stats`, `POST /api/scrape`),
сховище `NewsStore` через `Depends`.
Крок 3 — рефакторинг сховища:
- `NewsStore` у пам'яті → `NewsRepository` над SQLAlchemy (PostgreSQL або SQLite); сесія на запит — `get_db`;
- у відповіді з'явились `id` і `scraped_at` — їх дає база (`NewsOut`);
- повний CRUD окремої новини: `GET/PATCH/DELETE /api/news/{news_id}`, `POST /api/news`;
- той самий url удруге → `409 Conflict` (унікальність гарантує база);
- `Depends(get_db, scope="function")` — COMMIT до відповіді, а не після (див. SessionDep).
Крок 4 — Redis і middleware:
- кеш `GET /api/news` і `/api/news/stats` (cache-aside, заголовок X-Cache: HIT/MISS);
- middleware: X-Request-ID і X-Process-Time; rate limit на POST /api/scrape*; інвалідація кешу після COMMIT;
- фоновий збір: `POST /api/scrape/jobs` → 202 + job_id, статус — `GET /api/scrape/jobs/{job_id}`.
Крок 5 — тести: `pages` з `https://fakerbc.ua/` проходили перевірку (endswith) — сервер завантажив би
чужий сайт на прохання будь-кого; тепер `is_rbc_host` (models.py).

Запуск: alembic upgrade head && uvicorn news_hub.api:app --reload  →  http://127.0.0.1:8000/docs
(Redis: docker compose up -d redis; адреса — REDIS_URL)
"""
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, ValidationError, field_validator
from redis.asyncio import Redis
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .cache import NewsCache, get_redis, make_redis
from .db import SessionFactory, engine, get_db
from .jobs import JobStatus, JobStore, run_scrape_job
from .middleware import internal_error, invalidate_cache, rate_limit, request_context
from .models import NewsItem, is_rbc_host, validate_news
from .repository import NewsRepository
from .scraper import PageResult, ScrapeOutcome, scrape_all_async, scrape_sequential
from .snapshot import load_snapshot
from .tables import NewsRow

Scraper = Callable[[list[str] | None], Awaitable[ScrapeOutcome]]


def setup_logging() -> None:
    """uvicorn налаштовує лише свої логери; без цього рядки журналу news_hub нікуди не потрапили б."""
    logger = logging.getLogger("news_hub")
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%H:%M:%S"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    yield
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою


API_DESCRIPTION = """Новинний агрегатор: збирає новини з rbc.ua, перевіряє кожну моделлю `NewsItem` і віддає їх через
HTTP. Новини зберігаються у базі (PostgreSQL або SQLite).

**Крок 6: друге джерело — RSS «Української правди».**

## Як почати

1. `POST /api/scrape` з тілом `{"source": "snapshot"}` — завантажити збережений знімок стрічки (мережа не потрібна).
2. `GET /api/news?limit=5` — перші п'ять новин; `GET /api/news/{news_id}` — одна новина за `id`.
3. `GET /api/news/search?q=...` — пошук у заголовках; `GET /api/news/stats` — статистика.

## Кеш і ліміти

- `GET /api/news` і `GET /api/news/stats` кешуються в Redis на 60 с; заголовок `X-Cache` — `HIT` (з кешу) або `MISS` (з
  бази). Після будь-якого запису кеш скидається.
- Збір (`POST /api/scrape…`) — не більше 5 запитів за 60 с з однієї адреси.
- Понад ліміт → `429` і заголовок `Retry-After`: скільки секунд почекати.
- Кожна відповідь має заголовки `X-Request-ID` (id запиту для пошуку в журналі) і `X-Process-Time` (скільки тривала
  обробка).

## Помилки

Помилка — JSON з полем `detail`. Не пройшла перевірка параметрів чи тіла → `422`, а в `detail` — список: де помилка
(`loc`), що не так (`msg`) і її тип (`type`). Інші помилки — рядок: `{"detail": "новини 42 немає"}`.
"""

app = FastAPI(
    title="news_hub API",
    description=API_DESCRIPTION,
    version="0.6.0",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "news", "description": "Новини: читання, пошук, зміна й видалення"},
        {"name": "scrape", "description": "Зібрати новини з сайту rbc.ua або зі збереженого знімка; одразу або у фоні"},
        {"name": "system", "description": "Службові ендпоінти: чи працює сервер"},
    ],
)


# Middleware: останній зареєстрований — зовнішній. Запит іде request_context → rate_limit → invalidate_cache
# → ендпоінт, відповідь — у зворотному порядку.
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.middleware("http")(request_context)
app.add_exception_handler(Exception, internal_error)   # 500 теж з X-Request-ID (див. internal_error)


# ---------------------------------------------------------------------------
# Залежності
# ---------------------------------------------------------------------------

# scope="function": COMMIT у get_db виконується ДО відправлення відповіді. Без цього (FastAPI ≥ 0.118)
# код після yield іде вже після відповіді — клієнт отримав би 200, навіть якщо COMMIT не вдався.
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]


def get_repo(session: SessionDep) -> NewsRepository:
    return NewsRepository(session)


def get_scrapers() -> dict[str, Scraper]:
    return {"async": scrape_all_async, "sequential": scrape_sequential}


RepoDep = Annotated[NewsRepository, Depends(get_repo)]
RedisDep = Annotated[Redis, Depends(get_redis)]


def get_cache(redis: RedisDep) -> NewsCache:
    return NewsCache(redis)


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Для фонових задач: у них своя сесія (тести підміняють на тестову базу)."""
    return SessionFactory


CacheDep = Annotated[NewsCache, Depends(get_cache)]


async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]


# ---------------------------------------------------------------------------
# Моделі запитів і відповідей
# ---------------------------------------------------------------------------

class NewsOut(NewsItem):
    """NewsItem + те, що дає база. from_attributes — будується з об'єкта NewsRow."""
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="номер новини в базі: для /api/news/{news_id}", examples=[42])
    scraped_at: datetime = Field(description="коли новину збережено в базу")


class NewsCreate(BaseModel):
    """Тіло POST /api/news — як сирий рядок парсера; перевіряє NewsItem."""
    title: str
    url: str
    published_time: str = ""


class NewsPatch(BaseModel):
    """PATCH: лише ті поля, які передали."""
    title: str | None = Field(None, min_length=10, max_length=300)
    category: str | None = Field(None, min_length=2, max_length=100)

    @field_validator("title", "category")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        """Явний null — не «не змінювати», а спроба стерти обов'язкове поле: 422, а не 500 з NewsOut.
        Значення за замовчуванням валідатор не бачить, тож пропущене поле лишається непереданим."""
        if value is None:
            raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
        return value


class ScrapeRequest(BaseModel):
    source: Literal["live", "snapshot"] = Field("live", description="live — сайт; snapshot — збережений знімок")
    mode: Literal["async", "sequential"] = Field("async", description="сторінки одночасно чи по черзі")
    pages: list[HttpUrl] | None = Field(None, max_length=20, description="порожньо — стандартний список сторінок")

    @field_validator("pages")
    @classmethod
    def only_rbc(cls, pages: list[HttpUrl] | None) -> list[HttpUrl] | None:
        for url in pages or []:
            if not is_rbc_host(url.host):
                raise ValueError(f"сервер завантажує лише сторінки rbc.ua, а не {url.host}")
        return pages


class ScrapeReport(BaseModel):
    source: str = Field(description="live — сайт; snapshot — знімок")
    mode: str = Field(description="async — сторінки одночасно; sequential — по черзі")
    total_time: float = Field(description="скільки секунд тривав збір")
    pages: list[PageResult] = Field(description="кожна сторінка: час, кількість новин, помилка; для snapshot — []")
    news_found: int = Field(description="усього новин на сторінках (без дублікатів)")
    news_valid: int = Field(description="пройшли перевірку NewsItem")
    news_saved: int = Field(description="нових у базі")
    news_total: int = Field(description="у базі після збору")
    rejected: list[str] = Field(description="перші 5 причин відхилення")


class Stats(BaseModel):
    total: int = Field(description="усього новин", examples=[168])
    category: dict[str, int] = Field(description="категорія → кількість новин")
    lang: dict[str, int] = Field(description="мова → кількість новин")
    source: dict[str, int] = Field(description="джерело (домен) → кількість новин")


# ---------------------------------------------------------------------------
# Опис для /docs: відповіді з помилками, спільні для кількох ендпоінтів
# ---------------------------------------------------------------------------

def error_doc(description: str, detail: str) -> dict[str, Any]:
    """Відповідь з помилкою для /docs: коли вона буває і приклад тіла {"detail": ...}."""
    return {"description": description, "content": {"application/json": {"example": {"detail": detail}}}}


NEWS_NOT_FOUND = error_doc("Новини з таким `news_id` немає в базі.", "новини 42 немає")
NEWS_EXISTS = error_doc("Новина з таким `url` уже є в базі.",
                        "новина з url https://www.rbc.ua/ukr/news/kurs-1.html уже є")
SCRAPE_JOB_NOT_FOUND = error_doc("Задачі з таким `job_id` немає: неправильний id або минула доба.",
                                 "задачі 3f2a9c1b7d4e немає")
SCRAPE_TOO_MANY = error_doc("Забагато запитів на збір з однієї адреси: більше 5 за 60 с (`RATE_LIMIT_REQUESTS` за "
                            "`RATE_LIMIT_WINDOW`). Скільки секунд чекати — у заголовку `Retry-After`.",
                            "забагато запитів: 5 за 60 с; спробуй через 42 с")


# ---------------------------------------------------------------------------
# Ендпоінти: список, статистика, збір
# ---------------------------------------------------------------------------

HEALTH_DOC = """Відповідає `{"status": "ok"}`, якщо сервер запущений і приймає запити.

Нічого не читає й не змінює. Цю адресу періодично питають системи моніторингу: немає відповіді — сервер не працює.
"""


@app.get("/health", tags=["system"], summary="Сервер працює", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


NEWS_LIST = TypeAdapter(list[NewsOut])


def cached_json(payload: str | bytes, state: str) -> Response:
    return Response(content=payload, media_type="application/json", headers={"X-Cache": state})


LIST_NEWS_DOC = """Новини у базі з фільтрами й пагінацією, у порядку `id` (спершу давніші записи).

**Фільтри** (усі необов'язкові; задано кілька — мають виконатись усі):

- `category` — розділ сайту: `Новини`, `Економіка`, …;
- `source` — домен: `rbc.ua`, `auto.rbc.ua`, …;
- `lang` — мова: `uk` або `ru`.

**Пагінація:** `skip` — скільки новин пропустити, `limit` — скільки віддати (1–1000). Друга сторінка по 20 новин:
`?skip=20&limit=20`.

Приклад: `GET /api/news?lang=uk&limit=5` — п'ять новин українською.

**Кеш:** відповідь зберігається в Redis на 60 с. Заголовок `X-Cache`: `MISS` — порахували в базі, `HIT` — взяли з кешу.
Після будь-якого запису в новини кеш скидається.

Нічого не знайшлося — порожній список `[]`, а не помилка. Новин ще немає — спершу збери їх: `POST /api/scrape`.
Неправильне значення параметра (`limit=0`, `lang=en`) → `422`.
"""


@app.get("/api/news", response_model=list[NewsOut], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
async def list_news(
    repo: RepoDep,
    cache: CacheDep,
    skip: Annotated[int, Query(ge=0, description="скільки новин пропустити: для наступних сторінок")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="скільки новин віддати")] = 50,
    category: Annotated[str, Query(description="Новини, Економіка, …")] = "",
    source: Annotated[str, Query(description="rbc.ua, auto.rbc.ua, …")] = "",
    lang: Annotated[Literal["uk", "ru"] | None, Query(description="мова новини; не задано — усі")] = None,
) -> Response:
    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`. Відповідь кешується в Redis на 60 с."""
    key = await cache.key("list", {"skip": skip, "limit": limit, "category": category,
                                   "source": source, "lang": lang or ""})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")                       # база не потрібна
    rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
    payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")


SEARCH_NEWS_DOC = """Новини, у заголовку яких є рядок `q`, без урахування регістру: `?q=гривн` знайде і «Гривня», і
«гривні».

- `q` — від 2 до 60 символів;
- `limit` — скільки новин віддати, 1–100 (за замовчуванням 20).

Нічого не знайшлося — `[]`. Відповідь не кешується.
"""


@app.get("/api/news/search", response_model=list[NewsOut], tags=["news"], summary="Пошук у заголовках",
         description=SEARCH_NEWS_DOC)
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
) -> list[NewsRow]:
    """Оголошено ДО `/api/news/{news_id}`: інакше «search» потрапив би в news_id і отримав 422."""
    return await repo.search(q, limit)


NEWS_COUNT_DOC = """Скільки новин зараз у базі: `{"count": 168}`. Швидше, ніж завантажувати весь список.
"""


@app.get("/api/news/count", tags=["news"], summary="Кількість новин", description=NEWS_COUNT_DOC)
async def news_count(repo: RepoDep) -> dict[str, int]:
    return {"count": await repo.count()}


NEWS_STATS_DOC = """Скільки всього новин у базі (`total`) і скільки їх у кожній категорії, мові й джерелі.

Приклад: `{"total": 168, "category": {"Новини": 120, "Економіка": 30}, "lang": {"uk": 150, "ru": 18}, …}`.

Рахує база (`GROUP BY`). Відповідь кешується в Redis на 60 с (заголовок `X-Cache`).
"""


@app.get("/api/news/stats", response_model=Stats, tags=["news"], summary="Статистика новин", description=NEWS_STATS_DOC)
async def news_stats(repo: RepoDep, cache: CacheDep) -> Response:
    """Скільки новин у кожній категорії, мові й джерелі — GROUP BY у базі; кеш 60 с."""
    key = await cache.key("stats", {})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")
    payload = Stats(total=await repo.count(), **await repo.stats()).model_dump_json()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")


ScrapersDep = Annotated[dict[str, Scraper], Depends(get_scrapers)]


async def collect(request: ScrapeRequest, scrapers: dict[str, Scraper]) -> ScrapeOutcome:
    """Знімок або сторінки сайту → сирі новини (спільне для POST /api/scrape і фонового збору)."""
    if request.source == "snapshot":
        return ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    pages = [str(url) for url in request.pages] if request.pages else None
    return await scrapers[request.mode](pages)


SCRAPE_DOC = """Завантажує новини, перевіряє кожну моделлю `NewsItem` і зберігає нові у базу. Відповідь — звіт: скільки
новин знайдено (`news_found`), скільки пройшли перевірку (`news_valid`), скільки нових збережено (`news_saved`) і
скільки їх тепер усього (`news_total`).

**Тіло запиту** (усі поля необов'язкові):

- `source`: `live` — завантажити сторінки rbc.ua (потрібна мережа), `snapshot` — взяти збережений знімок стрічки (без
  мережі);
- `mode`: `async` — сторінки одночасно, `sequential` — по черзі (лише для `live`);
- `pages`: свій список сторінок — до 20 адрес, лише rbc.ua і його піддомени; не задано — стандартний список.

Приклад для першого запуску: `{"source": "snapshot"}`.

Новина, яка вже є у базі (той самий `url`), вдруге не зберігається. Сторінка, що не завантажилась, — не помилка запиту:
її помилка буде в `pages[].error`. Новини, що не пройшли перевірку, — у `rejected` (перші 5).

Невідоме значення `source` чи `mode`, не адреса або адреса не з rbc.ua в `pages`, більше 20 сторінок → `422`.

Кеш новин після цього скидається.

**Ліміт:** не більше 5 запитів на збір за 60 с з однієї адреси (разом з `POST /api/scrape/jobs`), далі `429`.
"""


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC,
          responses={429: SCRAPE_TOO_MANY})
async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    outcome = await collect(request, scrapers)
    valid, rejected = validate_news(outcome.news)
    saved = await repo.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=await repo.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )


START_SCRAPE_JOB_DOC = """Те саме, що `POST /api/scrape`, але без очікування: сервер одразу відповідає `202 Accepted` з
`job_id`, а збір іде вже після відповіді. Тіло — як у `POST /api/scrape`, наприклад `{"source": "snapshot"}`.

Статус задачі — `GET /api/scrape/jobs/{job_id}`: `queued` → `running` → `done` (або `failed`, текст — у `error`). Статус
зберігається в Redis добу.

Кеш новин скидає сама фонова задача, коли збереже нові новини.

**Ліміт:** не більше 5 запитів на збір за 60 с з однієї адреси (разом з `POST /api/scrape/jobs`), далі `429`.
"""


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


SCRAPE_JOB_DOC = """Стан задачі, яку створив `POST /api/scrape/jobs`: `status`, а коли задача закінчилась, —
`news_found`, `news_saved` і `finished_at` (або `error`, якщо збір не вдався).

Опитуй цю адресу раз на кілька секунд, доки `status` не стане `done` чи `failed`. Через добу після створення задача
зникає з Redis — тоді `404`.
"""


@app.get("/api/scrape/jobs/{job_id}", response_model=JobStatus, tags=["scrape"], summary="Статус фонового збору",
         description=SCRAPE_JOB_DOC, responses={404: SCRAPE_JOB_NOT_FOUND})
async def get_scrape_job(job_id: Annotated[str, Path(description="job_id з відповіді POST /api/scrape/jobs")],
                         redis: RedisDep) -> JobStatus:
    job = await JobStore(redis).get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі {job_id} немає")
    return job


DELETE_ALL_NEWS_DOC = """Видаляє всі новини з бази й повертає, скільки їх було: `{"deleted": 168}`. Скасувати це не
можна.

Кеш новин після цього скидається.
"""


@app.delete("/api/news", tags=["news"], summary="Видалити всі новини", description=DELETE_ALL_NEWS_DOC)
async def delete_all_news(repo: RepoDep) -> dict[str, int]:
    return {"deleted": await repo.clear()}


# ---------------------------------------------------------------------------
# CRUD окремої новини
# ---------------------------------------------------------------------------

CREATE_NEWS_DOC = """Створює новину з тіла запиту й повертає її разом з `id` (`201 Created`).

**Тіло запиту:**

- `title` — заголовок, 10–300 символів;
- `url` — адреса новини на rbc.ua, pravda.com.ua або epravda.com.ua;
- `published_time` — необов'язково: час `HH:MM` або дата з часом ISO (`2026-05-08T14:19:00`).

`source`, `lang` і `category` сервер визначає з `url` сам — так само, як для новин з парсера:
`https://www.rbc.ua/ukr/news/...` → `rbc.ua`, `uk`, `Новини`.

Приклад тіла:

```json
{"title": "Курс гривні на сьогодні: що змінилось",
 "url": "https://www.rbc.ua/ukr/news/kurs-1.html",
 "published_time": "14:19"}
```

Новина з таким самим `url` уже є → `409`. Заголовок закороткий, адреса не з rbc.ua, pravda.com.ua або epravda.com.ua →
`422`.

Кеш новин після цього скидається.
"""


@app.post("/api/news", response_model=NewsOut, status_code=status.HTTP_201_CREATED, tags=["news"],
          summary="Додати новину вручну", description=CREATE_NEWS_DOC, responses={409: NEWS_EXISTS})
async def create_news(body: NewsCreate, repo: RepoDep) -> NewsRow:
    """Додати новину вручну. Перевірка — та сама модель NewsItem, що й для парсера."""
    try:
        item = NewsItem.from_raw({"title": body.title, "url": body.url, "category": "",
                                  "description": "", "datetime": body.published_time})
    except ValidationError as error:
        raise HTTPException(422,
                            detail=error.errors(include_url=False, include_context=False)) from error
    try:
        return await repo.create(item)
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"новина з url {item.url} уже є") from error


GET_NEWS_DOC = """Повертає новину за її `id` у базі (`id` є в кожній новині зі списку `GET /api/news`).

Немає такої новини → `404`. `id` — ціле число: `abc` замість числа → `422`.
"""


@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина за id",
         description=GET_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def get_news(row: RowDep) -> NewsRow:
    return row


UPDATE_NEWS_DOC = """Змінює заголовок і/або категорію новини. Передавай лише ті поля, які міняєш: решта лишається як
була.

- `title` — 10–300 символів;
- `category` — 2–100 символів.

Приклад: `{"category": "Економіка"}`. Відповідь — новина після зміни.

`null` замість значення → `422`: поле обов'язкове, стерти його не можна. Немає такої новини → `404`.

Кеш новин після цього скидається.
"""


@app.patch("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Змінити новину",
           description=UPDATE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    """Змінити заголовок і/або категорію; поля, яких немає в тілі, не чіпаємо."""
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row


DELETE_NEWS_DOC = """Видаляє одну новину. Успіх — `204 No Content`, без тіла відповіді. Немає такої новини → `404`.

Кеш новин після цього скидається.
"""


@app.delete("/api/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["news"], summary="Видалити новину",
            description=DELETE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def delete_news(row: RowDep, repo: RepoDep) -> Response:
    await repo.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
