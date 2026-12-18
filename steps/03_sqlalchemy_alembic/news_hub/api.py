"""HTTP API агрегатора: FastAPI поверх парсера й моделі з кроку 2.

Крок 2: ядро `app/main.py` прототипу (`/api/news`, `/stats`, `POST /api/scrape`),
сховище `NewsStore` через `Depends`.
Крок 3 — рефакторинг сховища:
- `NewsStore` у пам'яті → `NewsRepository` над SQLAlchemy (PostgreSQL або SQLite); сесія на запит — `get_db`;
- у відповіді з'явились `id` і `scraped_at` — їх дає база (`NewsOut`);
- повний CRUD окремої новини: `GET/PATCH/DELETE /api/news/{news_id}`, `POST /api/news`;
- той самий url удруге → `409 Conflict` (унікальність гарантує база);
- `Depends(get_db, scope="function")` — COMMIT до відповіді, а не після (див. SessionDep).

Запуск: alembic upgrade head && uvicorn news_hub.api:app --reload  →  http://127.0.0.1:8000/docs
"""
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Path, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, ValidationError, field_validator
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from .db import engine, get_db
from .models import NewsItem, validate_news
from .repository import NewsRepository
from .scraper import PageResult, ScrapeOutcome, scrape_all_async, scrape_sequential
from .snapshot import load_snapshot
from .tables import NewsRow

Scraper = Callable[[list[str] | None], Awaitable[ScrapeOutcome]]


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    yield                                # таблиці створює міграція: alembic upgrade head
    await engine.dispose()               # після зупинки — закрити пул з'єднань


API_DESCRIPTION = """Новинний агрегатор: збирає новини з rbc.ua, перевіряє кожну моделлю `NewsItem` і віддає їх через
HTTP. Новини зберігаються у базі (PostgreSQL або SQLite).

**Крок 3: база даних. Кожна новина отримує `id`; з'явився пошук і зміна окремої новини.**

## Як почати

1. `POST /api/scrape` з тілом `{"source": "snapshot"}` — завантажити збережений знімок стрічки (мережа не потрібна).
2. `GET /api/news?limit=5` — перші п'ять новин; `GET /api/news/{news_id}` — одна новина за `id`.
3. `GET /api/news/search?q=...` — пошук у заголовках; `GET /api/news/stats` — статистика.

## Помилки

Помилка — JSON з полем `detail`. Не пройшла перевірка параметрів чи тіла → `422`, а в `detail` — список: де помилка
(`loc`), що не так (`msg`) і її тип (`type`). Інші помилки — рядок: `{"detail": "новини 42 немає"}`.
"""

app = FastAPI(
    title="news_hub API",
    description=API_DESCRIPTION,
    version="0.3.0",
    lifespan=lifespan,
    openapi_tags=[
        {"name": "news", "description": "Новини: читання, пошук, зміна й видалення"},
        {"name": "scrape", "description": "Зібрати новини з сайту rbc.ua або зі збереженого знімка"},
        {"name": "system", "description": "Службові ендпоінти: чи працює сервер"},
    ],
)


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


# ---------------------------------------------------------------------------
# Ендпоінти: список, статистика, збір
# ---------------------------------------------------------------------------

HEALTH_DOC = """Відповідає `{"status": "ok"}`, якщо сервер запущений і приймає запити.

Нічого не читає й не змінює. Цю адресу періодично питають системи моніторингу: немає відповіді — сервер не працює.
"""


@app.get("/health", tags=["system"], summary="Сервер працює", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


LIST_NEWS_DOC = """Новини у базі з фільтрами й пагінацією, у порядку `id` (спершу давніші записи).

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


@app.get("/api/news", response_model=list[NewsOut], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
async def list_news(
    repo: RepoDep,
    skip: Annotated[int, Query(ge=0, description="скільки новин пропустити: для наступних сторінок")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="скільки новин віддати")] = 50,
    category: Annotated[str, Query(description="Новини, Економіка, …")] = "",
    source: Annotated[str, Query(description="rbc.ua, auto.rbc.ua, …")] = "",
    lang: Annotated[Literal["uk", "ru"] | None, Query(description="мова новини; не задано — усі")] = None,
) -> list[NewsRow]:
    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`."""
    return await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")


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

Рахує база (`GROUP BY`).
"""


@app.get("/api/news/stats", response_model=Stats, tags=["news"], summary="Статистика новин", description=NEWS_STATS_DOC)
async def news_stats(repo: RepoDep) -> Stats:
    """Скільки новин у кожній категорії, мові й джерелі — GROUP BY у базі."""
    return Stats(total=await repo.count(), **await repo.stats())


SCRAPE_DOC = """Завантажує новини, перевіряє кожну моделлю `NewsItem` і зберігає нові у базу. Відповідь — звіт: скільки
новин знайдено (`news_found`), скільки пройшли перевірку (`news_valid`), скільки нових збережено (`news_saved`) і
скільки їх тепер усього (`news_total`).

**Тіло запиту** (усі поля необов'язкові):

- `source`: `live` — завантажити сторінки rbc.ua (потрібна мережа), `snapshot` — взяти збережений знімок стрічки (без
  мережі);
- `mode`: `async` — сторінки одночасно, `sequential` — по черзі (лише для `live`);
- `pages`: свій список сторінок — до 20 адрес, лише rbc.ua; не задано — стандартний список.

Приклад для першого запуску: `{"source": "snapshot"}`.

Новина, яка вже є у базі (той самий `url`), вдруге не зберігається. Сторінка, що не завантажилась, — не помилка запиту:
її помилка буде в `pages[].error`. Новини, що не пройшли перевірку, — у `rejected` (перші 5).

Невідоме значення `source` чи `mode`, не адреса або адреса не з rbc.ua в `pages`, більше 20 сторінок → `422`.
"""


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC)
async def scrape(
    request: ScrapeRequest,
    repo: RepoDep,
    scrapers: Annotated[dict[str, Scraper], Depends(get_scrapers)],
) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    if request.source == "snapshot":
        outcome = ScrapeOutcome(pages=[], news=load_snapshot(), total_time=0.0)
    else:
        pages = [str(url) for url in request.pages] if request.pages else None
        outcome = await scrapers[request.mode](pages)

    valid, rejected = validate_news(outcome.news)
    saved = await repo.add_many(valid)
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=saved, news_total=await repo.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )


DELETE_ALL_NEWS_DOC = """Видаляє всі новини з бази й повертає, скільки їх було: `{"deleted": 168}`. Скасувати це не
можна.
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
- `url` — адреса новини на rbc.ua;
- `published_time` — необов'язково: час `HH:MM` або дата з часом ISO (`2026-05-08T14:19:00`).

`source`, `lang` і `category` сервер визначає з `url` сам — так само, як для новин з парсера:
`https://www.rbc.ua/ukr/news/...` → `rbc.ua`, `uk`, `Новини`.

Приклад тіла:

```json
{"title": "Курс гривні на сьогодні: що змінилось",
 "url": "https://www.rbc.ua/ukr/news/kurs-1.html",
 "published_time": "14:19"}
```

Новина з таким самим `url` уже є → `409`. Заголовок закороткий, адреса не з rbc.ua → `422`.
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
"""


@app.patch("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Змінити новину",
           description=UPDATE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    """Змінити заголовок і/або категорію; поля, яких немає в тілі, не чіпаємо."""
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row


DELETE_NEWS_DOC = """Видаляє одну новину. Успіх — `204 No Content`, без тіла відповіді. Немає такої новини → `404`.
"""


@app.delete("/api/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["news"], summary="Видалити новину",
            description=DELETE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def delete_news(row: RowDep, repo: RepoDep) -> Response:
    await repo.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
