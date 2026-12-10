"""HTTP API агрегатора: FastAPI поверх парсера й моделі з кроку 1.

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
Крок 7 — аналіз LLM (llm.py, analysis.py):
- `POST /api/news/{news_id}/analyze` — підсумок, тема, тональність, ключові слова; результат — у рядку новини;
- `POST /api/analyze/jobs` — пакетний аналіз у фоні; статус — `GET /api/analyze/jobs/{job_id}`;
- клієнт LLM — через `Depends(get_llm_client)`: тести підміняють його на FakeLLM, без мережі й ключа;
- збій провайдера → 502, відкритий breaker або немає ключа → 503; фільтри `?ai_category=&sentiment=`.
Крок 8 — безпека (security.py, safe_fetch.py, webhooks.py):
- `POST /api/admin/token` — пароль адміна → JWT; кожен ендпоінт запису, збору й аналізу — лише з токеном
  (`dependencies=[AdminDep]`); читання новин лишається публічним;
- RSS-джерела адміна: `POST/GET/DELETE /api/sources`, `POST /api/sources/{id}/fetch` — завантаження лише
  через `safe_fetch` (без SSRF);
- `POST /api/webhooks/scrape` — збір за підписаним запитом зовнішнього планувальника (HMAC + час + id доставки).
Крок 9 — Telegram-бот (bot/, notify.py):
- з `BOT_TOKEN` у lifespan збираються Bot і Dispatcher; з `TELEGRAM_WEBHOOK_URL` — `setWebhook` із секретом;
- `POST /api/telegram/webhook` — update від Telegram (заголовок X-Telegram-Bot-Api-Secret-Token, `verify_secret_token`),
  обробка — після відповіді 200;
- після кожного збору (API, фонова задача, RSS-джерело) нові новини йдуть підписникам (`Notifier`).
Крок 11 — Compose: реєстрація бота в Telegram (setWebhook, меню) — фоновою задачею з повторами; недоступний
Telegram більше не зупиняє старт API.
Крок 10 — контейнер (Dockerfile):
- `GET /health` — «процес живий» (liveness, HEALTHCHECK образу): не торкається бази, тож падіння PostgreSQL
  не робить контейнер «unhealthy» і не змушує його перезапускати;
- `GET /health/ready` — «готовий приймати запити» (readiness): `SELECT 1` у базі й PING у Redis; інакше 503.

Запуск: alembic upgrade head && uvicorn news_hub.api:app --reload  →  http://127.0.0.1:8000/docs
(Redis: docker compose up -d redis; адреса — REDIS_URL)
"""
import asyncio
import itertools
import logging
import os
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Annotated, Any, Literal

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import Update
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Path, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, ValidationError, field_validator
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .analysis import AnalysisCache, InvalidLLMOutput, NewsAnalysis, Sentiment, Topic, analyze_news
from .cache import NewsCache, get_redis, make_redis
from .db import SessionFactory, engine, get_db
from .jobs import JobStatus, JobStore, new_job_id, run_analyze_job, run_scrape_job
from .llm import CircuitBreaker, CircuitOpen, GuardedLLM, LLMClient, LLMError, make_llm
from .middleware import SecurityHeadersMiddleware, invalidate_cache, rate_limit, request_context
from .models import NewsItem, is_rbc_host, validate_news
from .bot.factory import create_bot, create_dispatcher, set_commands
from .bot.settings import BotSettings, load_bot_settings
from .notify import Notifier
from .repository import NewsRepository, SourceRepository
from .rss import parse_pravda_rss
from .safe_fetch import DEFAULT_POLICY, FetchError, FetchPolicy, UnsafeURL, check_url, safe_fetch
from .scraper import PageResult, ScrapeOutcome, scrape_all_async, scrape_sequential
from .security import (AdminDep, AdminSettingsDep, LoginGuard, authenticate, create_access_token,
                       load_admin_settings, telegram_admin_ids)
from .snapshot import load_snapshot
from .tables import NewsRow, SourceRow
from .webhooks import WebhookRejected, claim_delivery, load_webhook_secret, verify_secret_token, verify_signature

logger = logging.getLogger("news_hub")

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
    app.state.admin = load_admin_settings()      # крок 8: None — адмінку не налаштовано (запис → 503)
    app.state.webhook_secret = load_webhook_secret()
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    app.state.llm = make_llm()           # None — немає ключа: аналіз відповідатиме 503
    await start_bot(app)                 # крок 9: без BOT_TOKEN — бота немає, API працює як раніше
    yield
    if app.state.bot_setup is not None:
        app.state.bot_setup.cancel()          # ще повторює реєстрацію — зупинити разом із застосунком
    if app.state.bot is not None:
        await app.state.bot.session.close()   # webhook НЕ видаляємо: під час перезапуску його вже міг
                                              # поставити новий процес, і Telegram перестав би надсилати update
    if app.state.llm is not None:
        await app.state.llm.aclose()     # HTTP-сесія клієнта LLM
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою


async def start_bot(app: FastAPI) -> None:
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_setup = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    app.state.dispatcher = create_dispatcher(SessionFactory, app.state.redis, app.state.llm,
                                             telegram_admin_ids(app.state.admin))
    # Крок 11: реєстрація в Telegram — у фоні. Раніше збій мережі до Telegram у lifespan зупиняв старт
    # усього API («Application startup failed»): контейнер перезапускався по колу, новини були недоступні.
    app.state.bot_setup = asyncio.create_task(register_bot(bot, settings))


TELEGRAM_RETRY_DELAYS = (1, 2, 5, 10, 30)       # секунд між спробами; далі — кожні 30 с


async def register_bot(bot: Bot, settings: BotSettings) -> bool:
    """setWebhook (якщо задано URL) і меню команд — з повторами, доки Telegram не відповість.

    Неправильний токен (401) повтор не виправить — лише запис у журнал. True — зареєстровано.
    """
    for attempt in itertools.count():
        try:
            if settings.webhook_url:
                await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                                      allowed_updates=["message"])
            await set_commands(bot)
            logger.info("Telegram: бот зареєстрований (спроба %s)", attempt + 1)
            return True
        except TelegramUnauthorizedError:
            logger.error("Telegram: BOT_TOKEN не прийнято (401) — бот не працюватиме, API працює")
            return False
        except (TelegramAPIError, OSError) as error:
            delay = TELEGRAM_RETRY_DELAYS[min(attempt, len(TELEGRAM_RETRY_DELAYS) - 1)]
            logger.warning("Telegram недоступний (%s): повтор через %s с", error, delay)
            await asyncio.sleep(delay)
    return False                                  # недосяжно: count() нескінченний; для mypy


def docs_enabled(value: str | None = None) -> bool:
    """/docs, /redoc і /openapi.json: локально — так; на публічному сервері — DOCS_ENABLED=false (Compose)."""
    value = os.getenv("DOCS_ENABLED", "true") if value is None else value
    return value.strip().lower() not in {"0", "false", "no", "off"}


DOCS = docs_enabled()

# Тіло запиту — не більше 1 МіБ: API приймає JSON, а не файли. FastAPI (з 0.164) рахує прочитані байти,
# навіть без Content-Length, і відповідає 413 ще до розбору JSON і до перевірки входу адміна.
# nginx (крок 11) має такий самий ліміт; цей працює й без проксі — у тестах і при запуску uvicorn напряму.
MAX_BODY_SIZE = 1024 * 1024

API_DESCRIPTION = """Новинний агрегатор: збирає новини з rbc.ua, перевіряє кожну моделлю `NewsItem` і віддає їх через
HTTP. Новини зберігаються у базі (PostgreSQL або SQLite). Мовна модель (Gemini або Anthropic) робить для новини
підсумок, тему й тональність. Telegram-бот показує новини й сповіщає підписників.

**Крок 11: Compose — nginx, PostgreSQL, Redis, бот.**

## Як почати

1. `POST /api/admin/token` з ім'ям і паролем адміна → `access_token`.
2. Кнопка **Authorize** угорі сторінки → встав `access_token` → **Authorize**.
3. `POST /api/scrape` з тілом `{"source": "snapshot"}` — завантажити збережений знімок стрічки.
4. `GET /api/news?limit=5`, `GET /api/news/search?q=...`, `GET /api/news/stats` — читання, токен не потрібен.

## Доступ

- Читання новин (`GET /api/news…`) — для всіх, без токена.
- Запис, збір, аналіз і RSS-джерела — лише адміну: заголовок `Authorization: Bearer <access_token>`. Немає токена чи він
  прострочений → `401`; адмін-доступ не налаштовано на сервері → `503`.
- Тіло запиту — не більше 1 МіБ, інакше `413`.

## Кеш і ліміти

- `GET /api/news` і `GET /api/news/stats` кешуються в Redis на 60 с; заголовок `X-Cache` — `HIT` (з кешу) або `MISS` (з
  бази). Після будь-якого запису кеш скидається.
- Збір (`POST /api/scrape…`) — не більше 5 запитів за 60 с з однієї адреси;
- аналіз LLM — не більше 10 запитів за 60 с з однієї адреси;
- вхід адміна — не більше 5 спроб за 300 с з однієї адреси.
- Понад ліміт → `429` і заголовок `Retry-After`: скільки секунд почекати.
- Кожна відповідь має заголовки `X-Request-ID` (id запиту для пошуку в журналі) і `X-Process-Time` (скільки тривала
  обробка).

## Помилки

Помилка — JSON з полем `detail`. Не пройшла перевірка параметрів чи тіла → `422`, а в `detail` — список: де помилка
(`loc`), що не так (`msg`) і її тип (`type`). Інші помилки — рядок: `{"detail": "новини 42 немає"}`.
"""

app = FastAPI(
    title="news_hub API",
    docs_url="/docs" if DOCS else None,
    redoc_url="/redoc" if DOCS else None,
    openapi_url="/openapi.json" if DOCS else None,
    description=API_DESCRIPTION,
    version="0.11.0",
    lifespan=lifespan,
    max_body_size=MAX_BODY_SIZE,
    openapi_tags=[
        {"name": "news", "description": "Новини: читання й пошук — для всіх; зміна й видалення — лише адміну"},
        {"name": "scrape", "description": "Зібрати новини з сайту rbc.ua або зі збереженого знімка; одразу або у фоні"},
        {"name": "analyze", "description": "Аналіз новин мовною моделлю: підсумок, тема, тональність"},
        {"name": "admin", "description": "Вхід адміна (JWT) і RSS-джерела"},
        {"name": "webhooks", "description": "Запити від інших систем, підписані HMAC: збір за розкладом"},
        {"name": "telegram", "description": "Webhook Telegram-бота: сюди Telegram надсилає повідомлення"},
        {"name": "system", "description": "Службові ендпоінти: чи працює сервер"},
    ],
)


# Middleware: останній зареєстрований — зовнішній. Запит іде request_context → SecurityHeaders → rate_limit
# → invalidate_cache → ендпоінт, відповідь — у зворотному порядку (тож і 429 отримує заголовки безпеки).
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.add_middleware(SecurityHeadersMiddleware)
app.middleware("http")(request_context)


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
SessionFactoryDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]


def get_notifier(request: Request, session_factory: SessionFactoryDep) -> Notifier | None:
    """Крок 9: хто сповіщає підписників після збору; None — бот вимкнений."""
    bot = request.app.state.bot
    return Notifier(bot, session_factory) if bot is not None else None


NotifierDep = Annotated[Notifier | None, Depends(get_notifier)]


def get_llm_client(request: Request) -> LLMClient:
    """Клієнт провайдера з lifespan. Тести підміняють саме цю залежність (FakeLLM)."""
    llm: LLMClient | None = request.app.state.llm
    if llm is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=anthropic + "
                                   "ANTHROPIC_API_KEY і ANTHROPIC_MODEL)")
    return llm


def get_llm(client: Annotated[LLMClient, Depends(get_llm_client)], redis: RedisDep) -> LLMClient:
    """Будь-який клієнт — лише через breaker."""
    return GuardedLLM(client, CircuitBreaker(redis))


LLMDep = Annotated[LLMClient, Depends(get_llm)]


@app.exception_handler(LLMError)
async def llm_error_handler(request: Request, error: Exception) -> JSONResponse:
    """Помилки LLM → HTTP: відкритий breaker — 503 з Retry-After; збій провайдера чи невалідна відповідь — 502."""
    if isinstance(error, CircuitOpen):
        return JSONResponse(status_code=503, headers={"Retry-After": str(error.retry_after)},
                            content={"detail": str(error)})
    reason = "невалідна відповідь моделі" if isinstance(error, InvalidLLMOutput) else "провайдер LLM недоступний"
    return JSONResponse(status_code=502, content={"detail": f"{reason}: {error}"})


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
    # аналіз LLM (крок 7); None — ще не аналізували
    summary: str | None = Field(default=None, description="про що новина, одним реченням")
    ai_category: str | None = Field(default=None, description="тема: Політика, Економіка, …, Інше")
    sentiment: str | None = Field(default=None, description="тональність: позитивна, нейтральна або негативна")
    keywords: list[str] | None = Field(default=None, description="до 5 ключових слів")
    analyzed_at: datetime | None = Field(default=None, description="коли проаналізовано; null — ще не аналізували")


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
    ai_category: dict[str, int] = Field(description="тема за аналізом LLM (лише проаналізовані)")
    sentiment: dict[str, int] = Field(description="тональність за аналізом LLM (лише проаналізовані)")


class AnalyzeOut(BaseModel):
    news_id: int = Field(description="id новини, яку аналізували")
    source: Literal["db", "cache", "llm"] = Field(description="db — уже був у базі; cache — з Redis; llm — новий виклик")
    model: str | None = Field(description="яка модель відповіла (None — без виклику)")
    input_tokens: int = Field(default=0, description="токенів у запиті до моделі; 0 — моделі не викликали")
    output_tokens: int = Field(default=0, description="токенів у відповіді моделі")
    analyzed_at: datetime = Field(description="коли зроблено аналіз")
    analysis: NewsAnalysis = Field(description="результат: summary, category, sentiment, keywords")


class AnalyzeJobRequest(BaseModel):
    limit: int = Field(20, ge=1, le=200, description="скільки неаналізованих новин обробити")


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
ANALYZE_JOB_NOT_FOUND = error_doc("Задачі аналізу з таким `job_id` немає: неправильний id, це задача "
                                  "збору або минула доба.", "задачі аналізу 3f2a9c1b7d4e немає")
ANALYZE_TOO_MANY = error_doc("Забагато запитів на аналіз з однієї адреси: більше 10 за 60 с (`ANALYZE_RATE_LIMIT`). "
                             "Скільки секунд чекати — у заголовку `Retry-After`.",
                             "забагато запитів: 10 за 60 с; спробуй через 42 с")
LLM_FAILED = error_doc("Провайдер LLM не відповів або двічі повернув відповідь, що не проходить перевірку.",
                       "провайдер LLM недоступний: timeout")
SOURCE_NOT_FOUND = error_doc("RSS-джерела з таким `source_id` немає.", "джерела 7 немає")
BODY_TOO_LARGE: dict[str, Any] = {"description": "Тіло запиту більше за 1 МіБ (`MAX_BODY_SIZE`).",
                                  "content": {"text/plain": {"example": "Content Too Large"}}}


Responses = dict[int | str, dict[str, Any]]
ADMIN_ONLY: Responses = {
    401: error_doc("Немає токена, він підроблений або прострочений. Новий токен — `POST /api/admin/token`.",
                   "потрібен токен: Authorization: Bearer <access_token>"),
    403: error_doc("Токен справжній, але без ролі адміністратора.", "потрібні права адміністратора"),
    503: error_doc("Адмін-доступ не налаштовано на сервері: не задано `JWT_SECRET` і `ADMIN_PASSWORD_HASH`.",
                   "адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH"),
}


# ---------------------------------------------------------------------------
# Ендпоінти: список, статистика, збір
# ---------------------------------------------------------------------------

HEALTH_DOC = """**Liveness:** процес живий і відповідає. Відповідь — завжди `{"status": "ok"}`.

Не звертається ні до бази, ні до Redis: якщо впаде PostgreSQL, контейнер не стане «unhealthy» і Docker не
перезапускатиме його марно. Цю адресу питає `HEALTHCHECK` образу.

Чи може сервер зараз обробляти запити — дивись `GET /health/ready`.
"""


@app.get("/health", tags=["system"], summary="Процес живий (liveness)", description=HEALTH_DOC)
async def health() -> dict[str, str]:
    return {"status": "ok"}


READY_DOC = """**Readiness:** чи може сервер зараз обробляти запити. Перевіряє базу (`SELECT 1`) і Redis (`PING`).

- усе працює → `200`, `"status": "ok"`;
- щось недоступне → `503`, `"status": "unavailable"`, а в `checks` замість `ok` — назва помилки.

Подробиці помилки (адреса бази, текст) назовні не віддаються — вони лише в журналі сервера.
"""


@app.get("/health/ready", tags=["system"], summary="База й Redis доступні (readiness)", description=READY_DOC,
         responses={200: {"description": "База й Redis відповідають.",
                         "content": {"application/json": {"example": {
                             "status": "ok", "checks": {"database": "ok", "redis": "ok"}}}}},
                    503: {"description": "База чи Redis недоступні: сервер живий, але запити з даними не обробить.",
                         "content": {"application/json": {"example": {
                             "status": "unavailable", "checks": {"database": "ok", "redis": "ConnectionError"}}}}}})
async def ready(db: SessionDep, redis: RedisDep) -> JSONResponse:
    """Назовні — лише «ok»/назва винятку: адреса бази й текст помилки лишаються в журналі."""
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as error:
        logger.warning("readiness: база недоступна: %s", error)
        checks["database"] = type(error).__name__
    try:
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as error:
        logger.warning("readiness: Redis недоступний: %s", error)
        checks["redis"] = type(error).__name__
    ok = all(value == "ok" for value in checks.values())
    return JSONResponse({"status": "ok" if ok else "unavailable", "checks": checks},
                        status_code=200 if ok else 503)


NEWS_LIST = TypeAdapter(list[NewsOut])


def cached_json(payload: str | bytes, state: str) -> Response:
    return Response(content=payload, media_type="application/json", headers={"X-Cache": state})


LIST_NEWS_DOC = """Новини у базі з фільтрами й пагінацією, у порядку `id` (спершу давніші записи).

**Фільтри** (усі необов'язкові; задано кілька — мають виконатись усі):

- `category` — розділ сайту: `Новини`, `Економіка`, …;
- `source` — домен: `rbc.ua`, `auto.rbc.ua`, …;
- `lang` — мова: `uk` або `ru`;
- `ai_category` — тема за аналізом LLM: `Політика`, `Економіка`, …, `Інше`;
- `sentiment` — тональність за аналізом LLM: `позитивна`, `нейтральна` або `негативна`.

Новини, яких ще не аналізували, під фільтри `ai_category` і `sentiment` не потрапляють.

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
    skip: int = Query(0, ge=0, description="скільки новин пропустити: для наступних сторінок"),
    limit: int = Query(50, ge=1, le=1000, description="скільки новин віддати"),
    category: str = Query("", description="Новини, Економіка, …"),
    source: str = Query("", description="rbc.ua, auto.rbc.ua, …"),
    lang: Literal["uk", "ru"] | None = Query(None, description="мова новини; не задано — усі"),
    ai_category: Topic | None = Query(None, description="тема за аналізом LLM"),
    sentiment: Sentiment | None = Query(None, description="тональність за аналізом LLM"),
) -> Response:
    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`. Відповідь кешується в Redis на 60 с."""
    key = await cache.key("list", {"skip": skip, "limit": limit, "category": category, "source": source,
                                   "lang": lang or "", "ai_category": ai_category or "",
                                   "sentiment": sentiment or ""})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")                       # база не потрібна
    rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "",
                           ai_category=ai_category or "", sentiment=sentiment or "")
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
    q: str = Query(min_length=2, max_length=60, description="слово або частина слова"),
    limit: int = Query(20, ge=1, le=100, description="скільки новин віддати"),
) -> list[NewsRow]:
    """Оголошено ДО `/api/news/{news_id}`: інакше «search» потрапив би в news_id і отримав 422."""
    return await repo.search(q, limit)


NEWS_COUNT_DOC = """Скільки новин зараз у базі: `{"count": 168}`. Швидше, ніж завантажувати весь список.
"""


@app.get("/api/news/count", tags=["news"], summary="Кількість новин", description=NEWS_COUNT_DOC)
async def news_count(repo: RepoDep) -> dict[str, int]:
    return {"count": await repo.count()}


NEWS_STATS_DOC = """Скільки всього новин у базі (`total`) і скільки їх у кожній категорії, мові, джерелі, темі й
тональності.

Приклад: `{"total": 168, "category": {"Новини": 120, "Економіка": 30}, "lang": {"uk": 150, "ru": 18}, …}`.

`ai_category` і `sentiment` рахують лише новини, які вже аналізували.

Рахує база (`GROUP BY`). Відповідь кешується в Redis на 60 с (заголовок `X-Cache`).
"""


@app.get("/api/news/stats", response_model=Stats, tags=["news"], summary="Статистика новин", description=NEWS_STATS_DOC)
async def news_stats(repo: RepoDep, cache: CacheDep) -> Response:
    """Скільки новин у кожній категорії, мові, джерелі, темі й тональності — GROUP BY у базі; кеш 60 с."""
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

Нові новини після відповіді надсилаються підписникам Telegram-бота.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/scrape", response_model=ScrapeReport, tags=["scrape"], summary="Зібрати новини", description=SCRAPE_DOC,
          dependencies=[AdminDep], responses={**ADMIN_ONLY, 413: BODY_TOO_LARGE, 429: SCRAPE_TOO_MANY})
async def scrape(request: ScrapeRequest, repo: RepoDep, scrapers: ScrapersDep, background: BackgroundTasks,
                 notifier: NotifierDep) -> ScrapeReport:
    """Завантажує сторінки (або знімок), перевіряє кожну новину моделлю `NewsItem`, зберігає нові."""
    outcome = await collect(request, scrapers)
    valid, rejected = validate_news(outcome.news)
    new = await repo.insert_new(valid)
    if notifier is not None and new:
        background.add_task(notifier, new)              # після відповіді — тобто вже після COMMIT
    return ScrapeReport(
        source=request.source, mode=request.mode, total_time=outcome.total_time, pages=outcome.pages,
        news_found=len(outcome.news), news_valid=len(valid), news_saved=len(new), news_total=await repo.count(),
        rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]],
    )


START_SCRAPE_JOB_DOC = """Те саме, що `POST /api/scrape`, але без очікування: сервер одразу відповідає `202 Accepted` з
`job_id`, а збір іде вже після відповіді. Тіло — як у `POST /api/scrape`, наприклад `{"source": "snapshot"}`.

Статус задачі — `GET /api/scrape/jobs/{job_id}`: `queued` → `running` → `done` (або `failed`, текст — у `error`). Статус
зберігається в Redis добу.

Кеш новин скидає сама фонова задача, коли збереже нові новини.

Нові новини після збору надсилаються підписникам Telegram-бота.

**Ліміт:** не більше 5 запитів на збір за 60 с з однієї адреси (разом з `POST /api/scrape/jobs`), далі `429`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/scrape/jobs", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["scrape"],
          summary="Зібрати новини у фоні", description=START_SCRAPE_JOB_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY, 413: BODY_TOO_LARGE, 429: SCRAPE_TOO_MANY})
async def start_scrape_job(request: ScrapeRequest, background: BackgroundTasks, redis: RedisDep,
                           scrapers: ScrapersDep, session_factory: SessionFactoryDep, notifier: NotifierDep,
                           ) -> JobStatus:
    """Відповідає одразу `202` з job_id; збір іде після відповіді. Статус — GET /api/scrape/jobs/{job_id}."""
    job = await JobStore(redis).create(request.source, request.mode)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(request, scrapers), redis, session_factory,
                        notifier)
    return job


SCRAPE_JOB_DOC = """Стан задачі, яку створив `POST /api/scrape/jobs` або `POST /api/webhooks/scrape`: `status`, а коли
задача закінчилась, — `news_found`, `news_saved` і `finished_at` (або `error`, якщо збір не вдався).

Опитуй цю адресу раз на кілька секунд, доки `status` не стане `done` чи `failed`. Через добу після створення задача
зникає з Redis — тоді `404`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.get("/api/scrape/jobs/{job_id}", response_model=JobStatus, tags=["scrape"], summary="Статус фонового збору",
         description=SCRAPE_JOB_DOC, dependencies=[AdminDep], responses={**ADMIN_ONLY, 404: SCRAPE_JOB_NOT_FOUND})
async def get_scrape_job(job_id: Annotated[str, Path(description="job_id з відповіді POST /api/scrape/jobs")],
                         redis: RedisDep) -> JobStatus:
    job = await JobStore(redis).get(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі {job_id} немає")
    return job


DELETE_ALL_NEWS_DOC = """Видаляє всі новини з бази й повертає, скільки їх було: `{"deleted": 168}`. Скасувати це не
можна.

Кеш новин після цього скидається.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.delete("/api/news", tags=["news"], summary="Видалити всі новини", description=DELETE_ALL_NEWS_DOC,
            dependencies=[AdminDep], responses=ADMIN_ONLY)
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

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/news", response_model=NewsOut, status_code=status.HTTP_201_CREATED, tags=["news"],
          summary="Додати новину вручну", description=CREATE_NEWS_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY, 409: NEWS_EXISTS, 413: BODY_TOO_LARGE})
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

Якщо новину вже аналізували, у відповіді є й результат аналізу: `summary`, `ai_category`, `sentiment`, `keywords`.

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

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.patch("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Змінити новину",
           description=UPDATE_NEWS_DOC, dependencies=[AdminDep],
           responses={**ADMIN_ONLY, 404: NEWS_NOT_FOUND, 413: BODY_TOO_LARGE})
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    """Змінити заголовок і/або категорію; поля, яких немає в тілі, не чіпаємо."""
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row


DELETE_NEWS_DOC = """Видаляє одну новину. Успіх — `204 No Content`, без тіла відповіді. Немає такої новини → `404`.

Кеш новин після цього скидається.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.delete("/api/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["news"], summary="Видалити новину",
            description=DELETE_NEWS_DOC, dependencies=[AdminDep], responses={**ADMIN_ONLY, 404: NEWS_NOT_FOUND})
async def delete_news(row: RowDep, repo: RepoDep) -> Response:
    await repo.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Аналіз LLM (крок 7)
# ---------------------------------------------------------------------------

ANALYZE_DOC = """Мовна модель (Gemini або Anthropic — залежить від `LLM_PROVIDER`) читає заголовок новини й повертає в
`analysis`:

- `summary` — про що новина, одним реченням українською;
- `category` — тема з переліку: `Політика`, `Економіка`, `Суспільство`, `Спорт`, `Світ`, `Технології`, `Інше`;
- `sentiment` — тональність: `позитивна`, `нейтральна` або `негативна`;
- `keywords` — до 5 ключових слів.

Результат зберігається в новині: після цього її бачать фільтри `ai_category` і `sentiment` у `GET /api/news`.

**Звідки відповідь** (поле `source`): `db` — новину вже аналізували, модель не викликалась; `cache` — такий самий
заголовок уже аналізували (кеш у Redis); `llm` — новий виклик моделі (`model`, `input_tokens`, `output_tokens`
показують, скільки він коштував).

`?force=true` — аналізувати заново, навіть якщо результат уже є.

**Ліміт:** не більше 10 запитів на аналіз за 60 с з однієї адреси (разом з `POST /api/analyze/jobs`), далі `429`.

Немає такої новини → `404`. Провайдер не відповів або двічі повернув відповідь, що не проходить перевірку → `502`.
Адмін-доступ або LLM не налаштовано, або провайдер тимчасово вимкнений (circuit breaker) → `503`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/news/{news_id}/analyze", response_model=AnalyzeOut, tags=["analyze"], summary="Аналіз новини LLM",
          description=ANALYZE_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY, 404: NEWS_NOT_FOUND, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED,
                     503: error_doc("Адмін-доступ не налаштовано, LLM не налаштовано (немає ключа API) "
                                    "або circuit breaker відкритий (скільки чекати — у `Retry-After`).",
                                    "LLM не налаштовано: задай GEMINI_API_KEY")})
async def analyze(row: RowDep, repo: RepoDep, llm: LLMDep, redis: RedisDep,
                  force: bool = Query(False, description="аналізувати заново, навіть якщо результат уже є")
                  ) -> AnalyzeOut:
    """Підсумок, тема, тональність і ключові слова заголовка. Уже проаналізовану новину модель не бачить удруге."""
    if row.analyzed_at is not None and not force:
        stored = NewsAnalysis.model_validate({"summary": row.summary, "category": row.ai_category,
                                              "sentiment": row.sentiment, "keywords": row.keywords or []})
        return AnalyzeOut(news_id=row.id, source="db", model=None, analyzed_at=row.analyzed_at, analysis=stored)
    result = await analyze_news(row.title, llm, AnalysisCache(redis), refresh=force)
    analyzed_at = await repo.save_analysis(row, result.analysis)
    return AnalyzeOut(news_id=row.id, source="cache" if result.cached else "llm",
                      model=None if result.cached else result.model, input_tokens=result.input_tokens,
                      output_tokens=result.output_tokens, analyzed_at=analyzed_at, analysis=result.analysis)


START_ANALYZE_JOB_DOC = """Пакетний аналіз: сервер одразу відповідає `202 Accepted` з `job_id`, а вже після відповіді по
одній обробляє новини, яких ще не аналізували, — не більше `limit` (1–200, за замовчуванням 20).

Тіло: `{"limit": 20}`. Статус і лічильники `news_analyzed` / `news_failed` — `GET /api/analyze/jobs/{job_id}`.

Чи налаштовано LLM, сервер перевіряє одразу: немає ключа API → `503`, задача не створюється.

**Ліміт:** не більше 10 запитів на аналіз за 60 с з однієї адреси (разом з `POST /api/analyze/jobs`), далі `429`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/analyze/jobs", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["analyze"],
          summary="Проаналізувати новини у фоні", description=START_ANALYZE_JOB_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY, 413: BODY_TOO_LARGE, 429: ANALYZE_TOO_MANY,
                     503: error_doc("Адмін-доступ не налаштовано або LLM не налаштовано (немає ключа API).",
                                    "LLM не налаштовано: задай GEMINI_API_KEY")})
async def start_analyze_job(request: AnalyzeJobRequest, background: BackgroundTasks, redis: RedisDep, llm: LLMDep,
                            session_factory: Annotated[async_sessionmaker[AsyncSession],
                                                       Depends(get_session_factory)],
                            ) -> JobStatus:
    """`202` з job_id одразу; новини без аналізу обробляються після відповіді, по одній."""
    job = await JobStore(redis).create("db", llm.name, kind="analyze")
    background.add_task(run_analyze_job, job.job_id, llm, request.limit, redis, session_factory)
    return job


ANALYZE_JOB_DOC = """Стан задачі з `POST /api/analyze/jobs`: `queued` → `running` → `done` (або `failed`, текст — у
`error`). `news_found` — скільки новин без аналізу знайшлося, `news_analyzed` — скільки проаналізовано, `news_failed` —
скільки не вдалося.

`job_id` задачі збору тут не знайдеться → `404`. Через добу задача зникає з Redis — теж `404`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.get("/api/analyze/jobs/{job_id}", response_model=JobStatus, tags=["analyze"], summary="Статус фонового аналізу",
         description=ANALYZE_JOB_DOC, dependencies=[AdminDep], responses={**ADMIN_ONLY, 404: ANALYZE_JOB_NOT_FOUND})
async def get_analyze_job(job_id: Annotated[str, Path(description="job_id з відповіді POST /api/analyze/jobs")],
                          redis: RedisDep) -> JobStatus:
    job = await JobStore(redis).get(job_id)
    if job is None or job.kind != "analyze":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі аналізу {job_id} немає")
    return job


# ---------------------------------------------------------------------------
# Адмін: вхід (крок 8)
# ---------------------------------------------------------------------------

class TokenRequest(BaseModel):
    username: str = Field(max_length=100)
    password: str = Field(max_length=1000)


class TokenResponse(BaseModel):
    access_token: str = Field(description="JWT: передавай у заголовку Authorization: Bearer <access_token>")
    token_type: Literal["bearer"] = Field(default="bearer", description="тип токена — завжди bearer")
    expires_in: int = Field(description="секунд")


ADMIN_TOKEN_DOC = """Обмінює ім'я й пароль адміністратора на токен доступу (JWT).

Тіло: `{"username": "admin", "password": "..."}`. Відповідь: `access_token`, `token_type` (`bearer`) і `expires_in` —
скільки секунд токен дійсний (за замовчуванням 30 хвилин, `JWT_EXPIRE_MINUTES`).

Далі передавай токен у заголовку `Authorization: Bearer <access_token>`. У `/docs`: кнопка **Authorize** → встав
`access_token` → закриті ендпоінти працюватимуть до кінця строку дії токена.

На неправильне ім'я і на неправильний пароль відповідь однакова — `401`: сервер не підказує, що саме не так.

**Ліміти:** не більше 5 спроб за 300 с з однієї адреси. Після 20 невдалих входів під одним іменем за 15 хвилин вхід під
цим іменем закривається для всіх адрес до кінця цих 15 хвилин. В обох випадках — `429` і `Retry-After`.

Адмін-доступ не налаштовано на сервері (`JWT_SECRET`, `ADMIN_PASSWORD_HASH`) → `503`.
"""


@app.post("/api/admin/token", response_model=TokenResponse, tags=["admin"], summary="Вхід адміна → JWT",
          description=ADMIN_TOKEN_DOC,
          responses={401: error_doc("Неправильне ім'я або пароль.", "неправильне ім'я або пароль"),
                     413: BODY_TOO_LARGE,
                     429: error_doc("Забагато спроб входу: з цієї адреси або під цим іменем. "
                                    "Скільки чекати — у `Retry-After`.",
                                    "забагато невдалих входів під цим іменем; спробуй через 600 с"),
                     503: error_doc("Адмін-доступ не налаштовано: не задано `JWT_SECRET` і `ADMIN_PASSWORD_HASH`.",
                                    "адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH")})
async def admin_token(body: TokenRequest, settings: AdminSettingsDep, redis: RedisDep,
                      response: Response) -> TokenResponse:
    """Одна відповідь на «немає такого імені» і «не той пароль» — не підказуємо, що саме не так.

    Два ліміти: middleware — спроби з однієї адреси, LoginGuard — невдачі на одне ім'я з усіх адрес.
    bcrypt (~0,2 с) — у пулі потоків: інакше кожна спроба входу зупиняла б цикл подій для всіх запитів.
    """
    guard = LoginGuard(redis)
    wait = await guard.retry_after(body.username)
    if wait:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, headers={"Retry-After": str(wait)},
                            detail=f"забагато невдалих входів під цим іменем; спробуй через {wait} с")
    if not await run_in_threadpool(authenticate, settings, body.username, body.password):
        await guard.failed(body.username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильне ім'я або пароль")
    await guard.succeeded(body.username)
    response.headers["Cache-Control"] = "no-store"           # токен не кешують ні браузер, ні проксі
    return TokenResponse(access_token=create_access_token(settings, body.username),
                         expires_in=settings.expire_minutes * 60)


# ---------------------------------------------------------------------------
# RSS-джерела адміна: чужі URL — лише через safe_fetch (крок 8)
# ---------------------------------------------------------------------------

def get_fetch_policy() -> FetchPolicy:
    """Що дозволено завантажувати. Тести підміняють: локальний сервер — лише там, де це явно потрібно."""
    return DEFAULT_POLICY


FetchPolicyDep = Annotated[FetchPolicy, Depends(get_fetch_policy)]


def get_sources(session: SessionDep) -> SourceRepository:
    return SourceRepository(session)


SourcesDep = Annotated[SourceRepository, Depends(get_sources)]


class SourceCreate(BaseModel):
    url: str = Field(max_length=500, examples=["https://www.pravda.com.ua/rss/view_news/"])
    name: str = Field(min_length=2, max_length=100)


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int = Field(description="id джерела: для /api/sources/{source_id}")
    url: str = Field(description="адреса RSS-стрічки")
    name: str = Field(description="назва джерела")
    created_at: datetime = Field(description="коли джерело додано")


class SourceFetchReport(BaseModel):
    source_id: int = Field(description="id джерела")
    final_url: str = Field(description="адреса після перенаправлень")
    redirects: int = Field(description="скільки було перенаправлень (не більше 3)")
    news_found: int = Field(description="усього новин у стрічці")
    news_valid: int = Field(description="пройшли перевірку NewsItem")
    news_saved: int = Field(description="нових у базі")
    rejected: list[str] = Field(description="перші 5 причин відхилення")


def unsafe(error: UnsafeURL) -> HTTPException:
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"заборонена адреса: {error}")


async def get_source_or_404(source_id: Annotated[int, Path(description="id джерела з GET /api/sources")],
                            sources: SourcesDep) -> SourceRow:
    row = await sources.get(source_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"джерела {source_id} немає")
    return row


SourceDep = Annotated[SourceRow, Depends(get_source_or_404)]


CREATE_SOURCE_DOC = """Зберігає адресу RSS-стрічки, з якої потім можна збирати новини:
`POST /api/sources/{source_id}/fetch`.

Тіло: `url` (до 500 символів) і `name` (2–100 символів). Приклад:
`{"url": "https://www.pravda.com.ua/rss/view_news/", "name": "Українська правда"}`.

Адреса перевіряється одразу, без звернення до мережі: лише `http` або `https`, порт 80 або 443, без логіна й пароля в
адресі, IP-адреса в адресі — лише публічна. Інакше → `400`. Куди адреса веде насправді (DNS, перенаправлення), сервер
перевіряє під час кожного збору.

Таке джерело вже є → `409`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/sources", response_model=SourceOut, status_code=status.HTTP_201_CREATED, tags=["admin"],
          summary="Додати RSS-джерело", description=CREATE_SOURCE_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY,
                     400: error_doc("Адреса заборонена: схема не http/https, інший порт, логін у адресі "
                                    "або не публічна IP.",
                                    "заборонена адреса: порт 8080: дозволено [80, 443]"),
                     409: error_doc("Джерело з такою адресою вже є.",
                                    "джерело https://www.pravda.com.ua/rss/view_news/ уже є"),
                     413: BODY_TOO_LARGE})
async def create_source(body: SourceCreate, sources: SourcesDep, policy: FetchPolicyDep) -> SourceRow:
    """Перевірка без мережі (схема, порт, IP в адресі); DNS і з'єднання перевіряються при кожному збиранні."""
    try:
        url = str(check_url(body.url, policy))
    except UnsafeURL as error:
        raise unsafe(error) from error
    try:
        return await sources.create(url, body.name)
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"джерело {url} уже є") from error


LIST_SOURCES_DOC = """Усі збережені RSS-джерела в порядку `id`: `id`, `url`, `name` і `created_at` (коли додано). Джерел
немає — `[]`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.get("/api/sources", response_model=list[SourceOut], tags=["admin"], summary="Список RSS-джерел",
         description=LIST_SOURCES_DOC, dependencies=[AdminDep], responses=ADMIN_ONLY)
async def list_sources(sources: SourcesDep) -> list[SourceRow]:
    return await sources.all()


DELETE_SOURCE_DOC = """Видаляє джерело зі списку. Новини, які з нього вже зібрано, лишаються в базі. Успіх —
`204 No Content`, без тіла відповіді. Немає такого джерела → `404`.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.delete("/api/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["admin"],
            summary="Видалити RSS-джерело", description=DELETE_SOURCE_DOC, dependencies=[AdminDep],
            responses={**ADMIN_ONLY, 404: SOURCE_NOT_FOUND})
async def delete_source(row: SourceDep, sources: SourcesDep) -> Response:
    await sources.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


FETCH_SOURCE_DOC = """Завантажує RSS-стрічку джерела, розбирає її (RSS 2.0), перевіряє кожну новину моделлю `NewsItem` і
зберігає нові в базу. Приймаються новини з rbc.ua, pravda.com.ua і epravda.com.ua; решта потрапляє в `rejected`.

Завантаження — лише через захищений клієнт `safe_fetch`: перед з'єднанням він перевіряє, куди насправді веде адреса
(DNS), так само перевіряє кожне перенаправлення (не більше 3), обмежує розмір (2 МБ) і час (10 с) відповіді. Так сервер
не можна змусити звернутися до внутрішньої мережі (SSRF).

Відповідь — звіт: `final_url` (адреса після перенаправлень), `redirects`, скільки новин знайдено, пройшло перевірку й
нових збережено; `rejected` — перші 5 причин відхилення. Сам вміст стрічки назовні не віддається.

Адреса чи перенаправлення ведуть туди, куди серверу не можна → `400`. Джерело не відповіло, відповідь завелика або це не
RSS → `502`. Немає такого джерела → `404`.

Кеш новин після збору скидається.

Нові новини після відповіді надсилаються підписникам Telegram-бота.

**Доступ:** лише адмін — заголовок `Authorization: Bearer <токен>` (токен дає `POST /api/admin/token`; у `/docs` —
кнопка **Authorize**).
"""


@app.post("/api/sources/{source_id}/fetch", response_model=SourceFetchReport, tags=["admin"],
          summary="Зібрати новини з RSS-джерела", description=FETCH_SOURCE_DOC, dependencies=[AdminDep],
          responses={**ADMIN_ONLY,
                     400: error_doc("Адреса джерела або перенаправлення веде туди, куди серверу не можна "
                                    "(не публічна IP тощо).",
                                    "заборонена адреса: адреса 10.0.0.5 — приватна мережа"),
                     404: SOURCE_NOT_FOUND,
                     502: error_doc("Джерело не відповіло, відповідь завелика, не того типу або це не RSS.",
                                    "джерело недоступне: таймаут 10.0 с")})
async def fetch_source(row: SourceDep, repo: RepoDep, policy: FetchPolicyDep, background: BackgroundTasks,
                       notifier: NotifierDep) -> SourceFetchReport:
    """RSS → `parse_pravda_rss` (RSS 2.0) → `NewsItem` → база. Вміст відповіді назовні не віддаємо — лише підсумок."""
    try:
        result = await safe_fetch(row.url, policy)
    except UnsafeURL as error:
        raise unsafe(error) from error
    except FetchError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"джерело недоступне: {error}") from error
    try:
        raw = parse_pravda_rss(result.text())
    except ValueError as error:                        # пошкоджений XML
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, detail=f"це не RSS: {error}") from error
    valid, rejected = validate_news(raw)
    new = await repo.insert_new(valid)
    if notifier is not None and new:
        background.add_task(notifier, new)
    return SourceFetchReport(source_id=row.id, final_url=result.url, redirects=result.redirects,
                             news_found=len(raw), news_valid=len(valid), news_saved=len(new),
                             rejected=[f"{r.raw['url']}: {'; '.join(r.errors)}" for r in rejected[:5]])


# ---------------------------------------------------------------------------
# Вхідні webhook (крок 8)
# ---------------------------------------------------------------------------

def get_webhook_secret(request: Request) -> bytes:
    secret: bytes | None = request.app.state.webhook_secret
    if secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="webhook вимкнено: задай WEBHOOK_SECRET")
    return secret


SCRAPE_WEBHOOK_DOC = """Для зовнішнього планувальника (cron, GitHub Actions): запускає фоновий збір, як
`POST /api/scrape/jobs`, але замість токена адміна запит підписується спільним секретом `WEBHOOK_SECRET`.

**Заголовки:**

- `X-Webhook-Timestamp` — час відправлення, секунди Unix;
- `X-Webhook-Delivery` — унікальний id доставки: 8–64 символи `A-Z a-z 0-9 _ -`;
- `X-Webhook-Signature` — `sha256=` + HMAC-SHA256(секрет, `<timestamp>.<delivery>.<тіло>`) у hex.

Тіло — як у `POST /api/scrape/jobs`; порожнє тіло — те саме, що `{}`. Підпис рахується від сирих байтів тіла, тож
надіслати треба рівно ті байти, які підписали.

- нова доставка → `202` і нова задача (статус — `GET /api/scrape/jobs/{job_id}`);
- повтор з тим самим `X-Webhook-Delivery` → `200` і та сама задача: збір удруге не запускається;
- немає заголовків, підпис не збігається або запит старший за 5 хвилин → `401`.

Вручну з `/docs` такий запит не надішлеш: підпис треба порахувати (функція `sign` у `news_hub/webhooks.py`).

Нові новини після збору надсилаються підписникам Telegram-бота.
"""


@app.post("/api/webhooks/scrape", response_model=JobStatus, status_code=status.HTTP_202_ACCEPTED, tags=["webhooks"],
          summary="Збір за підписаним запитом", description=SCRAPE_WEBHOOK_DOC,
          responses={200: {"description": "Повтор доставки з тим самим `X-Webhook-Delivery`: та сама задача, "
                                         "збір удруге не запускається.", "model": JobStatus},
                     401: error_doc("Немає заголовків підпису, підпис не збігається або запит старший за 5 хвилин.",
                                    "підпис не збігається"),
                     409: error_doc("Та сама доставка ще обробляється: перший запит ще не встиг створити задачу.",
                                    "ця доставка ще обробляється"),
                     413: BODY_TOO_LARGE,
                     422: {"description": "Підпис правильний, але тіло — не JSON або не проходить "
                                         "перевірку `ScrapeRequest`."},
                     503: error_doc("Webhook вимкнено: на сервері не задано `WEBHOOK_SECRET`.",
                                    "webhook вимкнено: задай WEBHOOK_SECRET")})
async def scrape_webhook(request: Request, response: Response, background: BackgroundTasks, redis: RedisDep,
                         scrapers: ScrapersDep, notifier: NotifierDep,
                         secret: Annotated[bytes, Depends(get_webhook_secret)],
                         session_factory: Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)],
                         ) -> JobStatus:
    """Тіло — як у POST /api/scrape/jobs. Спершу підпис сирих байтів, лише потім розбір JSON."""
    body = await request.body()
    try:
        delivery = verify_signature(secret, request.headers, body)
    except WebhookRejected as error:
        raise HTTPException(error.status_code, detail=str(error)) from error
    try:
        scrape_request = ScrapeRequest.model_validate_json(body or b"{}")
    except ValidationError as error:         # include_input=False: сирі bytes у відповідь JSON не серіалізуються
        raise HTTPException(422, detail=error.errors(include_url=False, include_context=False,
                                                      include_input=False)) from error
    store, job_id = JobStore(redis), new_job_id()
    if (existing := await claim_delivery(redis, delivery, job_id)) is not None:
        previous = await store.get(existing)
        if previous is None:              # перша доставка ще не встигла створити завдання
            raise HTTPException(status.HTTP_409_CONFLICT, detail="ця доставка ще обробляється")
        response.status_code = status.HTTP_200_OK
        return previous
    job = await store.create(scrape_request.source, scrape_request.mode, job_id=job_id)
    background.add_task(run_scrape_job, job.job_id, lambda: collect(scrape_request, scrapers), redis, session_factory,
                        notifier)
    return job


# ---------------------------------------------------------------------------
# Telegram webhook (крок 9)
# ---------------------------------------------------------------------------

TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"


TELEGRAM_WEBHOOK_DOC = """Сюди Telegram надсилає повідомлення боту (update), коли бот працює в режимі webhook
(`TELEGRAM_WEBHOOK_URL`). Людям і власним клієнтам викликати цю адресу не потрібно.

Telegram додає заголовок `X-Telegram-Bot-Api-Secret-Token` із секретом, який сервер передав йому в `setWebhook`. Секрет
не збігається → `401`.

Сервер одразу відповідає `{"ok": true}`, а обробляє update (команди `/news`, `/digest`, підписки…) вже після відповіді:
Telegram чекає швидкої відповіді, а не дочекавшись — надсилає той самий update ще раз.

Бот вимкнений (`BOT_TOKEN` не задано) або працює через polling → `503`. Тіло — не update Telegram → `400`.
"""


@app.post("/api/telegram/webhook", tags=["telegram"], summary="Update від Telegram", description=TELEGRAM_WEBHOOK_DOC,
          responses={400: error_doc("Тіло запиту — не update Telegram.", "це не update Telegram"),
                     401: error_doc("Секретний заголовок `X-Telegram-Bot-Api-Secret-Token` не збігається.",
                                    "неправильний секрет webhook"),
                     413: BODY_TOO_LARGE,
                     503: error_doc("Бот вимкнений або працює в режимі polling.",
                                    "бот вимкнений або працює через polling")})
async def telegram_webhook(request: Request, background: BackgroundTasks) -> dict[str, bool]:
    """Telegram надсилає update сюди з секретом у заголовку (setWebhook(secret_token=…)).

    Відповідаємо одразу, обробка — після відповіді: Telegram чекає 200 і, не дочекавшись, надсилає update
    повторно. Порядок перевірок — як у webhook кроку 8: спершу секрет, потім розбір тіла.
    """
    bot, dispatcher, settings = request.app.state.bot, request.app.state.dispatcher, request.app.state.telegram
    if bot is None or dispatcher is None or settings is None or settings.webhook_secret is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="бот вимкнений або працює через polling")
    if not verify_secret_token(settings.webhook_secret.encode(), request.headers.get(TELEGRAM_SECRET_HEADER)):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="неправильний секрет webhook")
    try:
        update = Update.model_validate(await request.json(), context={"bot": bot})
    except (ValueError, ValidationError) as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="це не update Telegram") from error
    background.add_task(dispatcher.feed_update, bot, update)
    return {"ok": True}
