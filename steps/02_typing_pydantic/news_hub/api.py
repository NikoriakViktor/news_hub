"""HTTP API агрегатора: FastAPI поверх парсера й моделі `NewsItem`.

Ендпоінти ті самі, що в кроці 1. Рефакторинг кроку 2 — словники стають моделями:
- відповідь `GET /api/news` — `list[NewsItem]`: у /docs видно поля, сміття не доходить до клієнта;
- `POST /api/scrape` перевіряє кожну новину (`validate_news`), відхилені — у `rejected`;
- мова, джерело й категорія — з розібраного URL у моделі, а не зі шматка рядка в сховищі;
- адреси в `pages` — `HttpUrl` з валідатором замість ручної перевірки в ендпоінті;
- звіт і статистика — моделі `ScrapeReport` і `Stats` замість словників.

Від прототипу (`app/main.py`, 618 рядків: скрапінг, MongoDB, NLP) ще з кроку 1:
- MongoDB у кожному ендпоінті → `NewsStore` через `Depends` (крок 3 підставить базу);
- `@app.on_event("startup")` (застарів) → lifespan-залежність `Depends(get_store, scope="lifespan")`;
- рядки з regex (`pattern="^(async|sequential)$"`) → `Literal`;
- `POST /api/scrape` приймав будь-які URL → лише сторінки rbc.ua; `source="snapshot"` — знімок.

Запуск: fastapi dev  →  http://127.0.0.1:8000/docs  (адреса застосунку — у pyproject.toml)
"""
from collections.abc import Awaitable, Callable, Iterator
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Query
from pydantic import BaseModel, Field, HttpUrl, field_validator

from .models import NewsItem, validate_news
from .scraper import PageResult, ScrapeOutcome, scrape_all_async, scrape_sequential
from .snapshot import load_snapshot
from .store import NewsStore

Scraper = Callable[[list[str] | None], Awaitable[ScrapeOutcome]]


API_DESCRIPTION = """Новинний агрегатор: збирає новини з rbc.ua, перевіряє кожну моделлю `NewsItem` і віддає їх через
HTTP. Новини зберігаються у пам'яті процесу.

**Крок 2: типи і Pydantic — новини перевірені моделлю. Сховище в пам'яті: після перезапуску сервера воно порожнє.**

## Як почати

1. `POST /api/scrape` з тілом `{"source": "snapshot"}` — завантажити збережений знімок стрічки (мережа не потрібна).
2. `GET /api/news?limit=5` — перші п'ять новин.
3. `GET /api/news/stats` — скільки новин у кожній категорії, мові й джерелі.

## Помилки

Помилка — JSON з полем `detail`. Не пройшла перевірка параметрів чи тіла → `422`, а в `detail` — список: де помилка
(`loc`), що не так (`msg`) і її тип (`type`).
"""

app = FastAPI(
    title="news_hub API",
    description=API_DESCRIPTION,
    version="0.2.0",
    openapi_tags=[
        {"name": "news", "description": "Новини: читання й видалення"},
        {"name": "scrape", "description": "Зібрати новини з сайту rbc.ua або зі збереженого знімка"},
        {"name": "system", "description": "Службові ендпоінти: чи працює сервер"},
    ],
)


# ---------------------------------------------------------------------------
# Залежності: звідки ендпоінт бере сховище і скрапер
# ---------------------------------------------------------------------------

def get_store() -> Iterator[NewsStore]:
    """Одне сховище на весь час роботи застосунку: lifespan-залежність (FastAPI 0.166+).

    Код до `yield` FastAPI виконує один раз при старті, після `yield` — при зупинці.
    Ендпоінти отримують той самий об'єкт через `StoreDep`.
    """
    store = NewsStore()                  # при старті застосунку, до першого запиту
    yield store                          # тут сервер працює
    store.clear()                        # при зупинці


def get_scrapers() -> dict[str, Scraper]:
    return {"async": scrape_all_async, "sequential": scrape_sequential}


StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]


# ---------------------------------------------------------------------------
# Моделі запитів і відповідей
# ---------------------------------------------------------------------------

class ScrapeRequest(BaseModel):
    source: Literal["live", "snapshot"] = Field("live", description="live — сайт; snapshot — збережений знімок")
    mode: Literal["async", "sequential"] = Field("async", description="сторінки одночасно чи по черзі")
    pages: list[HttpUrl] | None = Field(None, max_length=20, description="порожньо — стандартний список сторінок")

    @field_validator("pages")
    @classmethod
    def only_rbc(cls, pages: list[HttpUrl] | None) -> list[HttpUrl] | None:
        for url in pages or []:
            if not (url.host or "").endswith("rbc.ua"):
                raise ValueError(f"сервер завантажує лише сторінки rbc.ua, а не {url.host}")
        return pages


class ScrapeReport(BaseModel):
    source: str = Field(description="live — сайт; snapshot — знімок")
    mode: str = Field(description="async — сторінки одночасно; sequential — по черзі")
    total_time: float = Field(description="скільки секунд тривав збір")
    pages: list[PageResult] = Field(description="кожна сторінка: час, кількість новин, помилка; для snapshot — []")
    news_found: int = Field(description="усього новин на сторінках (без дублікатів)")
    news_valid: int = Field(description="пройшли перевірку NewsItem")
    news_saved: int = Field(description="нових у сховищі")
    news_total: int = Field(description="у сховищі після збору")
    rejected: list[str] = Field(description="перші 5 причин відхилення")


class Stats(BaseModel):
    total: int = Field(description="усього новин", examples=[168])
    category: dict[str, int] = Field(description="категорія → кількість новин")
    lang: dict[str, int] = Field(description="мова → кількість новин")
    source: dict[str, int] = Field(description="джерело (домен) → кількість новин")


# ---------------------------------------------------------------------------
# Ендпоінти
# ---------------------------------------------------------------------------

HEALTH_DOC = """Відповідає `{"status": "ok"}`, якщо сервер запущений і приймає запити.

Нічого не читає й не змінює. Цю адресу періодично питають системи моніторингу: немає відповіді — сервер не працює.
"""


@app.get("/health", tags=["system"], summary="Сервер працює", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


LIST_NEWS_DOC = """Новини у сховищі з фільтрами й пагінацією, у порядку додавання.

**Фільтри** (усі необов'язкові; задано кілька — мають виконатись усі):

- `category` — розділ сайту: `Новини`, `Економіка`, …;
- `source` — домен: `rbc.ua`, `auto.rbc.ua`, …;
- `lang` — мова: `uk` або `ru`.

**Пагінація:** `skip` — скільки новин пропустити, `limit` — скільки віддати (1–1000). Друга сторінка по 20 новин:
`?skip=20&limit=20`.

Приклад: `GET /api/news?lang=uk&limit=5` — п'ять новин українською.

Нічого не знайшлося — порожній список `[]`, а не помилка. Новин ще немає — спершу збери їх: `POST /api/scrape`.
Неправильне значення параметра (`limit=0`, `lang=en`) → `422`.
"""


@app.get("/api/news", response_model=list[NewsItem], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
async def list_news(
    store: StoreDep,
    skip: Annotated[int, Query(ge=0, description="скільки новин пропустити: для наступних сторінок")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="скільки новин віддати")] = 50,
    category: Annotated[str, Query(description="Новини, Економіка, …")] = "",
    source: Annotated[str, Query(description="rbc.ua, auto.rbc.ua, …")] = "",
    lang: Annotated[Literal["uk", "ru"] | None, Query(description="мова новини; не задано — усі")] = None,
) -> list[NewsItem]:
    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`."""
    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")


NEWS_COUNT_DOC = """Скільки новин зараз у сховищі: `{"count": 168}`. Швидше, ніж завантажувати весь список.
"""


@app.get("/api/news/count", tags=["news"], summary="Кількість новин", description=NEWS_COUNT_DOC)
async def news_count(store: StoreDep) -> dict[str, int]:
    return {"count": store.count()}


NEWS_STATS_DOC = """Скільки всього новин у сховищі (`total`) і скільки їх у кожній категорії, мові й джерелі.

Приклад: `{"total": 168, "category": {"Новини": 120, "Економіка": 30}, "lang": {"uk": 150, "ru": 18}, …}`.
"""


@app.get("/api/news/stats", response_model=Stats, tags=["news"], summary="Статистика новин", description=NEWS_STATS_DOC)
async def news_stats(store: StoreDep) -> Stats:
    """Скільки новин у кожній категорії, мові й джерелі."""
    return Stats(total=store.count(), **store.stats())


SCRAPE_DOC = """Завантажує новини, перевіряє кожну моделлю `NewsItem` і зберігає нові у сховище. Відповідь — звіт:
скільки новин знайдено (`news_found`), скільки пройшли перевірку (`news_valid`), скільки нових збережено (`news_saved`)
і скільки їх тепер усього (`news_total`).

**Тіло запиту** (усі поля необов'язкові):

- `source`: `live` — завантажити сторінки rbc.ua (потрібна мережа), `snapshot` — взяти збережений знімок стрічки (без
  мережі);
- `mode`: `async` — сторінки одночасно, `sequential` — по черзі (лише для `live`);
- `pages`: свій список сторінок — до 20 адрес, лише rbc.ua; не задано — стандартний список.

Приклад для першого запуску: `{"source": "snapshot"}`.

Новина, яка вже є у сховищі (той самий `url`), вдруге не зберігається. Сторінка, що не завантажилась, — не помилка
запиту: її помилка буде в `pages[].error`. Новини, що не пройшли перевірку, — у `rejected` (перші 5).

Невідоме значення `source` чи `mode`, не адреса або адреса не з rbc.ua в `pages`, більше 20 сторінок → `422`.
"""


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC)
async def scrape(
    request: ScrapeRequest,
    store: StoreDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    if request.source == "snapshot":
        outcome = ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    else:
        pages = [str(url) for url in request.pages] if request.pages else None
        outcome = await scrapers[request.mode](pages)

    valid, rejected = validate_news(outcome.news)
    saved = store.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=store.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )


DELETE_ALL_NEWS_DOC = """Видаляє всі новини зі сховища й повертає, скільки їх було: `{"deleted": 168}`. Скасувати це не
можна.
"""


@app.delete("/api/news", tags=["news"], summary="Видалити всі новини", description=DELETE_ALL_NEWS_DOC)
async def delete_all_news(store: StoreDep) -> dict[str, int]:
    return {"deleted": store.clear()}
