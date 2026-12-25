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
- після кожного збору (API, фонова задача, RSS-джерело) нові новини йдуть підписникам (`Notifier`);
- бот — фронтенд цього API (bot/client.py): у режимі webhook він живе тут і ходить у API через
  `httpx.ASGITransport(app)`; ендпоінти для бота й людей: підписки й налаштування чату (роль `bot`),
  `GET /api/features`, `GET /api/digest`, `POST /api/news/{id}/explain`, `POST /api/ask`;
- свіжі новини самі: цикл розкладу в lifespan — збирач (`SCRAPE_INTERVAL_MINUTES`) і ранковий дайджест;
- Mini App: `GET /app` (сторінка) і `POST /api/webapp/auth` (перевірка initData); живе оновлення —
  WebSocket `GET /ws/news` (Redis pub/sub, live.py);
- «Тиша замість потоку»: теми своїми словами (`/api/subscriptions/{chat_id}/topics`, topics.py);
- «Одна подія — одна картка»: після збору нові новини розбираються по подіях (events.py), `GET /api/events`;
- пошук (search.py, websearch.py): без регістру кирилиці, за основами й варіантами слів; `GET /api/search` —
  ще й у мережі (Google Новини), коли в базі замало; світові стрічки (sites.py) — фільтр `group` у /api/events.
Крок 11 — Compose: реєстрація бота в Telegram (setWebhook, меню, опис) — фоновою задачею з повторами; недоступний
Telegram більше не зупиняє старт API.
Крок 10 — контейнер (Dockerfile):
- `GET /health` — «процес живий» (liveness, HEALTHCHECK образу): не торкається бази, тож падіння PostgreSQL
  не робить контейнер «unhealthy» і не змушує його перезапускати;
- `GET /health/ready` — «готовий приймати запити» (readiness): `SELECT 1` у базі й PING у Redis; інакше 503.
Крок 13 — потоки (streams.py): відповідь іде частинами, поки її ще рахують:
- `GET /api/news/export` — вся стрічка, JSON Lines; `GET /api/jobs/{job_id}/events` — перебіг фонової задачі, SSE;
- `POST /api/analytics/summary/stream` — підсумок дня слово за словом, SSE.

Запуск: alembic upgrade head && uvicorn news_hub.api:app --reload  →  http://127.0.0.1:8000/docs
(Redis: docker compose up -d redis; адреса — REDIS_URL)
"""
import asyncio
import itertools
import logging
import os
from collections import Counter
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable, Sequence
from contextlib import aclosing, asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path as FilePath
from typing import Annotated, Any, Literal

import httpx
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramUnauthorizedError
from aiogram.types import Update
from fastapi import (BackgroundTasks, Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response, WebSocket,
                     status)
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, TypeAdapter, ValidationError, field_validator
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import assist, live
from .analysis import AnalysisCache, InvalidLLMOutput, NewsAnalysis, Sentiment, Topic, analyze_news
from .bot.client import NewsHubClient
from .bot.factory import allowed_updates, create_bot, create_dispatcher, setup_bot_profile
from .bot.formatting import normalize_keyword
from .bot.settings import BotSettings, load_bot_settings, load_webapp_url
from .cache import NewsCache, get_redis, make_redis
from .collector import Collector, load_collect_interval, load_foreign_feeds, run_due, run_schedule
from .db import SessionFactory, engine, get_db
from .digest import Digest, build_digest
from . import analytics, events
from .events import EventGrouper
from .jobs import JobStatus, JobStore, new_job_id, run_analyze_job, run_scrape_job
from .llm import ANALYSIS_OFF, CircuitBreaker, CircuitOpen, GuardedLLM, LLMClient, LLMError, is_real_llm, make_llm
from .middleware import (LIMITS, RateLimiter, SecurityHeadersMiddleware, internal_error, invalidate_cache, rate_client,
                         rate_limit, request_context)
from .lead import article_fetcher
from .models import NewsItem, is_rbc_host, validate_news
from .notify import MorningDigest, Notifier, NotifyReport
from .repository import (ChatSettingsRepository, NewNews, NewsRepository, SourceRepository, SubscriptionRepository,
                         TopicRepository, refresh_search_text)
from .rss import parse_pravda_rss
from .safe_fetch import DEFAULT_POLICY, FetchError, FetchPolicy, UnsafeURL, check_url, safe_fetch
from .scraper import PageResult, ScrapeOutcome, scrape_all_async, scrape_sequential
from .search import expand, llm_variants
from .security import (AdminDep, AdminSettingsDep, BotDep, LoginGuard, ReaderDep, TokenSigner, authenticate,
                       create_access_token, load_admin_settings, telegram_admin_ids)
from .snapshot import load_snapshot
from .streams import EXPORT_PAGE, DayText, ExportEnd, day_text_key, job_events, summary_events
from .tables import ChatSettingsRow, NewsRow, SourceRow, TopicRow
from .telemetry import APP_TELEMETRY
from .topics import MAX_TOPICS, TopicNotifier, topic_keywords
from .sites import GROUPS, Group, Lang, site_name
from .webapp_auth import InitDataError, verify_init_data
from .websearch import WEB_THRESHOLD, WebItem, WebResult, WebStatus, web_fetcher, web_search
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
    app.state.live = live.ConnectionManager()               # крок 9: клієнти WebSocket /ws/news
    app.state.live_origins = live.load_allowed_origins()
    app.state.webapp_url = load_webapp_url()
    app.state.web_fetch = web_fetcher() if load_web_search() else None     # крок 9: пошук у мережі
    background = [asyncio.create_task(live.listen(app.state.redis, app.state.live))]
    await start_bot(app)                 # крок 9: без BOT_TOKEN — бота немає, API працює як раніше
    app.state.schedule = scheduled_tasks(app)               # крок 15: ті самі задачі запускає й POST /api/webhooks/tick
    if app.state.schedule:
        background.append(asyncio.create_task(run_schedule(app.state.schedule)))
    yield
    for task in background:                                 # розклад і слухач Redis — разом із застосунком
        task.cancel()
    await asyncio.gather(*background, return_exceptions=True)
    if app.state.bot_setup is not None:
        app.state.bot_setup.cancel()          # ще повторює реєстрацію — зупинити разом із застосунком
    if app.state.bot_client is not None:
        await app.state.bot_client.aclose()
    if app.state.bot is not None:
        await app.state.bot.session.close()   # webhook НЕ видаляємо: під час перезапуску його вже міг
                                              # поставити новий процес, і Telegram перестав би надсилати update
    if app.state.llm is not None:
        await app.state.llm.aclose()     # HTTP-сесія клієнта LLM
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою


async def start_bot(app: FastAPI) -> None:
    """Крок 9: бот у процесі API. Сповіщення, збирач і ранковий дайджест — тут у будь-якому режимі.

    У режимі webhook тут же й обробка update: бот ходить у цей самий застосунок через `httpx.ASGITransport(app)` —
    той самий клієнт API, що й у polling, з усіма middleware, але без мережі й без запиту «самому собі».
    """
    app.state.telegram = settings = load_bot_settings()
    app.state.bot = app.state.dispatcher = app.state.bot_client = app.state.bot_setup = None
    if settings is None:
        return
    app.state.bot = bot = create_bot(settings.token, settings.api_url)
    signer = TokenSigner(app.state.admin) if app.state.admin is not None else None
    app.state.bot_client = client = NewsHubClient("http://news_hub", signer, transport=httpx.ASGITransport(app=app))
    app.state.dispatcher = dp = create_dispatcher(client, app.state.redis, telegram_admin_ids(app.state.admin),
                                                  settings.webapp_url)
    # Крок 11: реєстрація в Telegram — у фоні. Раніше збій мережі до Telegram у lifespan зупиняв старт
    # усього API («Application startup failed»): контейнер перезапускався по колу, новини були недоступні.
    app.state.bot_setup = asyncio.create_task(register_bot(bot, settings, allowed_updates(dp)))


TELEGRAM_RETRY_DELAYS = (1, 2, 5, 10, 30)       # секунд між спробами; далі — кожні 30 с


async def register_bot(bot: Bot, settings: BotSettings, updates: list[str]) -> bool:
    """setWebhook (якщо задано URL) і профіль бота (команди, опис, кнопка меню) — з повторами, доки Telegram
    не відповість. updates — типи update, які бот обробляє: без callback_query кнопки мовчали б.

    Неправильний токен (401) повтор не виправить — лише запис у журнал. True — зареєстровано.
    """
    for attempt in itertools.count():
        try:
            if settings.webhook_url:
                await bot.set_webhook(settings.webhook_url, secret_token=settings.webhook_secret,
                                      allowed_updates=updates)
            await setup_bot_profile(bot, settings.webapp_url)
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


def scheduled_tasks(app: FastAPI) -> list[Callable[[], Awaitable[object]]]:
    """Що робить цикл розкладу: збирач (якщо SCRAPE_INTERVAL_MINUTES) і ранковий дайджест (якщо є бот)."""
    tasks: list[Callable[[], Awaitable[object]]] = []
    if (interval := load_collect_interval()) is not None:
        tasks.append(Collector(SessionFactory, app.state.redis, interval,
                               notify=fanout_for(app, app.state.redis, SessionFactory), llm=app.state.llm,
                               foreign=load_foreign_feeds(), fetch_article=article_fetcher()))
    if app.state.bot is not None:
        tasks.append(MorningDigest(app.state.bot, SessionFactory, app.state.llm))
    return tasks


def load_web_search(value: str | None = None) -> bool:
    """WEB_SEARCH=on|off (типово on): чи шукати в мережі, коли в базі замало (websearch.py)."""
    value = os.getenv("WEB_SEARCH", "on") if value is None else value
    return value.strip().lower() not in {"0", "false", "no", "off"}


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

**Крок 13: потоки.**

## Як почати

1. `POST /api/admin/token` з ім'ям і паролем адміна → `access_token`.
2. Кнопка **Authorize** угорі сторінки → встав `access_token` → **Authorize**.
3. `POST /api/scrape` з тілом `{"source": "snapshot"}` — завантажити збережений знімок стрічки.
4. `GET /api/news?limit=5`, `GET /api/news/search?q=...`, `GET /api/news/stats` — читання, токен не потрібен.

## Telegram-бот і Mini App

Бот — фронтенд цього API: кожна його кнопка — запит сюди. Службові ендпоінти бота (підписки, налаштування чату)
приймають лише токен ролі `bot`, який бот підписує сам ключем `JWT_SECRET`. «Поясни простіше», «Запитати» і аналіз
новини — з токеном адміна, бота (від імені людини: заголовок `X-Bot-User`) або людини з Mini App
(`POST /api/webapp/auth`). Сторінка Mini App — `GET /app`.

**Живе оновлення:** WebSocket `GET /ws/news` (його немає в цьому списку: OpenAPI не описує WebSocket). Після кожного
збору, що зберіг нові новини, сервер надсилає `{"type": "news", "items": [{"id", "title", "url"}]}`; раз на 25 с —
`{"type": "ping"}`. Токен не потрібен; браузерам — лише з того самого хоста або з `LIVE_ALLOWED_ORIGINS`.

## Доступ

- Читання новин (`GET /api/news…`) — для всіх, без токена.
- Запис, збір, аналіз і RSS-джерела — лише адміну: заголовок `Authorization: Bearer <access_token>`. Немає токена чи він
  прострочений → `401`; адмін-доступ не налаштовано на сервері → `503`.
- Тіло запиту — не більше 1 МіБ, інакше `413`.

## Кеш і ліміти

- `GET /api/news` і `GET /api/news/stats` кешуються в Redis на 60 с; заголовок `X-Cache` — `HIT` (з кешу) або `MISS` (з
  бази). Після будь-якого запису кеш скидається.
- Збір (`POST /api/scrape…`) — не більше 5 запитів за 60 с з однієї адреси;
- аналіз LLM, «простіше» і питання — не більше 10 запитів за 60 с з однієї адреси (через бота — на людину);
- вхід адміна — не більше 5 спроб за 300 с з однієї адреси.
- Понад ліміт → `429` і заголовок `Retry-After`: скільки секунд почекати.
- Кожна відповідь має заголовки `X-Request-ID` (id запиту для пошуку в журналі) і `X-Process-Time` (скільки тривала
  обробка).

## Потоки

Три ендпоінти віддають відповідь частинами: `GET /api/news/export` (JSON Lines), `GET /api/jobs/{job_id}/events` і
`POST /api/analytics/summary/stream` (Server-Sent Events). Код `200` там означає «почали», а не «все вдалося»: про
завершення каже останній рядок (`end`) чи подія (`done`, `error`). Немає її — з'єднання обірвалось.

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
    version="0.15.0",
    lifespan=lifespan,
    telemetry=APP_TELEMETRY,             # крок 14: куди надсилати — змінні середовища OTEL_*
    max_body_size=MAX_BODY_SIZE,
    openapi_tags=[
        {"name": "news", "description": "Новини: читання й пошук — для всіх; зміна й видалення — лише адміну"},
        {"name": "scrape", "description": "Зібрати новини з сайту rbc.ua або зі збереженого знімка; одразу або у фоні"},
        {"name": "analyze", "description": "Аналіз новин мовною моделлю: підсумок, тема, тональність"},
        {"name": "admin", "description": "Вхід адміна (JWT) і RSS-джерела"},
        {"name": "webhooks", "description": "Запити від інших систем, підписані HMAC: збір за розкладом"},
        {"name": "telegram", "description": "Webhook Telegram-бота: сюди Telegram надсилає повідомлення"},
        {"name": "bot", "description": "Службові ендпоінти Telegram-бота: підписки (слова й теми) і налаштування "
                                       "чату (роль `bot`)"},
        {"name": "events", "description": "Одна подія — одна картка: новини різних сайтів про те саме"},
        {"name": "assist", "description": "Для людей: дайджест, «поясни простіше», питання до новин"},
        {"name": "webapp", "description": "Mini App: сторінка і вхід через initData Telegram"},
        {"name": "system", "description": "Службові ендпоінти: чи працює сервер"},
    ],
)


# Middleware: останній зареєстрований — зовнішній. Запит іде request_context → SecurityHeaders → rate_limit
# → invalidate_cache → ендпоінт, відповідь — у зворотному порядку (тож і 429 отримує заголовки безпеки).
app.middleware("http")(invalidate_cache)
app.middleware("http")(rate_limit)
app.add_middleware(SecurityHeadersMiddleware)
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
SessionFactoryDep = Annotated[async_sessionmaker[AsyncSession], Depends(get_session_factory)]


def notifier_for(app: FastAPI, session_factory: async_sessionmaker[AsyncSession]) -> Notifier | None:
    """Крок 9: хто сповіщає підписників після збору; None — бот вимкнений."""
    bot = app.state.bot
    return Notifier(bot, session_factory) if bot is not None else None


@dataclass
class NewsFanout:
    """Крок 9: що відбувається з новими новинами після будь-якого збору.

    0) розбір по подіях (events.py): та сама подія з кількох сайтів — один event_id;
    1) у канал Redis → WebSocket `/ws/news` (Mini App оновлюється сама); 2) підписникам на слова в Telegram;
    3) підписникам на теми своїми словами (topics.py). 2 і 3 — якщо є бот.
    Викликається після COMMIT: фоновою задачею після відповіді, з фонового збору або зі збирача за розкладом.
    Кожен крок — окремо: збій одного (Redis, модель) не зупиняє решту.
    """
    redis: Redis
    notifier: Notifier | None
    events: EventGrouper | None = None
    topics: TopicNotifier | None = None

    async def __call__(self, news: Sequence[NewNews]) -> NotifyReport | None:
        if self.events is not None:
            try:
                news, _ = await self.events(news)
            except Exception:
                logger.exception("події: розбір не вдався — новини підуть як окремі події")
        try:
            await live.publish_news(self.redis, news)
        except Exception:                                  # живе оновлення — зручність, а не умова збору
            logger.exception("live: публікація в Redis не вдалася")
        report = await self.notifier(news) if self.notifier is not None else None
        if self.topics is not None:
            try:
                await self.topics(news)
            except Exception:
                logger.exception("теми: розсилка не вдалася")
        return report


def fanout_for(app: FastAPI, redis: Redis, session_factory: async_sessionmaker[AsyncSession]) -> NewsFanout:
    bot, llm = app.state.bot, app.state.llm
    return NewsFanout(redis, notifier_for(app, session_factory), EventGrouper(session_factory, llm),
                      TopicNotifier(bot, session_factory, llm) if bot is not None else None)


def get_notifier(request: Request, session_factory: SessionFactoryDep, redis: RedisDep) -> NewsFanout:
    return fanout_for(request.app, redis, session_factory)


NotifierDep = Annotated[NewsFanout, Depends(get_notifier)]


def get_llm_client(request: Request) -> LLMClient:
    """Клієнт провайдера з lifespan. Тести підміняють саме цю залежність (FakeLLM)."""
    llm: LLMClient | None = request.app.state.llm
    if llm is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="LLM не налаштовано: задай GEMINI_API_KEY (або LLM_PROVIDER=claude + "
                                   "ANTHROPIC_API_KEY)")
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
    original_title: str | None = Field(default=None, description="крок 9: оригінал англійською, якщо title — переклад")
    lead: str | None = Field(default=None, description="крок 9: опис зі стрічки сайту чи сторінки статті, без HTML, "
                                                       "до 200 символів; null — опису немає")
    brief: str | None = Field(default=None, description="крок 9: опис одним реченням від моделі (до 160 символів), "
                                                        "написаний під час збору; null — немає (тоді показуйте lead)")

    @field_validator("lead", "brief", mode="before")
    @classmethod
    def empty_is_null(cls, value: Any) -> Any:
        """У базі "" — «шукали, опису немає»; клієнтам однаково: null."""
        return value or None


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
READER_ONLY: Responses = {
    401: error_doc("Немає токена, він підроблений або прострочений.", "потрібен токен: Authorization: Bearer <access_token>"),
    403: error_doc("Токен справжній, але з невідомою роллю.", "невідома роль токена"),
    503: ADMIN_ONLY[503],
}
BOT_ONLY: Responses = {
    401: READER_ONLY[401],
    403: error_doc("Токен справжній, але не Telegram-бота (роль не `bot`).", "лише для Telegram-бота"),
    503: ADMIN_ONLY[503],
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
- `lang` — мова: `uk`, `ru` або `en` (світові стрічки без перекладу);
- `ai_category` — тема за аналізом LLM: `Політика`, `Економіка`, …, `Інше`;
- `sentiment` — тональність за аналізом LLM: `позитивна`, `нейтральна` або `негативна`.

Новини, яких ще не аналізували, під фільтри `ai_category` і `sentiment` не потрапляють.

**Порядок:** за замовчуванням спершу давніші; `newest=true` — спершу найновіші (так показують бот і Mini App).

**Пагінація:** `skip` — скільки новин пропустити, `limit` — скільки віддати (1–1000). Друга сторінка по 20 новин:
`?skip=20&limit=20`.

Приклад: `GET /api/news?lang=uk&limit=5` — п'ять новин українською.

**Опис у картці:** `brief` — одне речення від моделі (пише збирач, коли є модель), `lead` — опис зі стрічки сайту
чи сторінки статті. Показуйте `brief`, а якщо він `null` — `lead`; обидва `null` — лише заголовок. Ті самі поля —
у `/api/news/search`, `/api/search`, `/api/events`, `/api/ask` і `/api/digest`.

**Кеш:** відповідь зберігається в Redis на 60 с. Заголовок `X-Cache`: `MISS` — порахували в базі, `HIT` — взяли з кешу.
Після будь-якого запису в новини кеш скидається.

Нічого не знайшлося — порожній список `[]`, а не помилка. Новин ще немає — спершу збери їх: `POST /api/scrape`.
Неправильне значення параметра (`limit=0`, `lang=de`) → `422`.
"""


@app.get("/api/news", response_model=list[NewsOut], tags=["news"], summary="Список новин", description=LIST_NEWS_DOC)
async def list_news(
    repo: RepoDep,
    cache: CacheDep,
    skip: Annotated[int, Query(ge=0, description="скільки новин пропустити: для наступних сторінок")] = 0,
    limit: Annotated[int, Query(ge=1, le=1000, description="скільки новин віддати")] = 50,
    category: Annotated[str, Query(description="Новини, Економіка, …")] = "",
    source: Annotated[str, Query(description="rbc.ua, auto.rbc.ua, …")] = "",
    lang: Annotated[Lang | None, Query(description="мова новини (крок 9: ще й en); не задано — усі")] = None,
    ai_category: Annotated[Topic | None, Query(description="тема за аналізом LLM")] = None,
    sentiment: Annotated[Sentiment | None, Query(description="тональність за аналізом LLM")] = None,
    newest: Annotated[bool, Query(description="крок 9: спершу найновіші (стрічка бота й Mini App)")] = False,
) -> Response:
    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`. Відповідь кешується в Redis на 60 с."""
    key = await cache.key("list", {"skip": skip, "limit": limit, "category": category, "source": source,
                                   "lang": lang or "", "ai_category": ai_category or "",
                                   "sentiment": sentiment or "", "newest": newest})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")                       # база не потрібна
    rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "",
                           ai_category=ai_category or "", sentiment=sentiment or "", newest=newest)
    payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")


SEARCH_NEWS_DOC = """Новини, у заголовку яких є рядок `q`, без урахування регістру: `?q=гривн` знайде і «Гривня», і
«гривні». Крок 9: регістр не важить і для кирилиці в SQLite (`?q=нбу` знайде «НБУ»); шукаємо також в оригінальному
заголовку, підсумку й ключових словах. Основи слів, синоніми й пошук у мережі — у `GET /api/search`.

- `q` — від 2 до 60 символів;
- `limit` — скільки новин віддати, 1–100 (за замовчуванням 20);
- `newest=true` — спершу найновіші.

Нічого не знайшлося — `[]`. Відповідь не кешується.
"""


@app.get("/api/news/search", response_model=list[NewsOut], tags=["news"], summary="Пошук у заголовках",
         description=SEARCH_NEWS_DOC)
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
    newest: Annotated[bool, Query(description="крок 9: спершу найновіші")] = False,
) -> list[NewsRow]:
    """Оголошено ДО `/api/news/{news_id}`: інакше «search» потрапив би в news_id і отримав 422."""
    return await repo.search(q, limit, newest=newest)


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
    if new:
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


EXPORT_NEWS_DOC = """Уся стрічка одним запитом: **JSON Lines** (`application/jsonl`) — кожен рядок відповіді є окремим JSON.

Рядки йдуть у порядку `id`; клієнт показує чи зберігає кожен одразу, не чекаючи кінця. Останній рядок —
`{"end": true, "count": …, "skipped": …, "last_id": …}`. Немає його — відповідь обірвалась: запитай ще раз з
`after_id` останньої отриманої новини. Так само беруть лише нове: `after_id=<last_id минулого експорту>`.

Рядок бази, що не проходить перевірку `NewsOut`, пропускаємо й рахуємо в `skipped`. **Доступ:** токен адміна, бота або
людини з Mini App.
"""


# До `/api/news/{news_id}`: інакше «export» спробували б прочитати як id новини → 422
@app.get("/api/news/export", tags=["news"], summary="Експорт стрічки потоком", description=EXPORT_NEWS_DOC,
         dependencies=[ReaderDep], responses=READER_ONLY)
async def export_news(session_factory: SessionFactoryDep,
                      after_id: Annotated[int, Query(ge=0, description="лише новини з id, більшим за цей")] = 0
                      ) -> AsyncIterable[NewsOut | ExportEnd]:
    count = skipped = 0
    while True:
        async with session_factory() as session:          # з'єднання — на одну сторінку, а не на весь потік
            rows = await NewsRepository(session).page_after(after_id, EXPORT_PAGE)
        for row in rows:
            after_id = row.id
            try:
                news = NewsOut.model_validate(row)
            except ValidationError as error:
                skipped += 1
                logger.warning("експорт: новину %s пропущено, полів з помилкою: %s", row.id, error.error_count())
                continue
            count += 1
            yield news
        if len(rows) < EXPORT_PAGE:
            break
    yield ExportEnd(count=count, skipped=skipped, last_id=after_id)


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
    # новий заголовок — новий рядок пошуку (крок 9)
    refresh_search_text(row)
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
Запит бота з заголовком `X-Bot-User` рахується на цю людину, а не на весь бот.

Немає такої новини → `404`. Провайдер не відповів або двічі повернув відповідь, що не проходить перевірку → `502`.
Адмін-доступ або LLM не налаштовано, або провайдер тимчасово вимкнений (circuit breaker) → `503`.

**Доступ:** з токеном — адмін (`POST /api/admin/token`), Telegram-бот (кнопка «🤖 Аналіз») або людина з Mini App
(`POST /api/webapp/auth`). Без токена → `401`: кожен виклик моделі коштує грошей.
"""


@app.post("/api/news/{news_id}/analyze", response_model=AnalyzeOut, tags=["analyze"], summary="Аналіз новини LLM",
          description=ANALYZE_DOC, dependencies=[ReaderDep],
          responses={**READER_ONLY, 404: NEWS_NOT_FOUND, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED,
                     503: error_doc("Адмін-доступ не налаштовано, LLM не налаштовано (немає ключа API) "
                                    "або circuit breaker відкритий (скільки чекати — у `Retry-After`).",
                                    "LLM не налаштовано: задай GEMINI_API_KEY")})
async def analyze(row: RowDep, repo: RepoDep, llm: LLMDep, redis: RedisDep,
                  force: Annotated[bool, Query(description="аналізувати заново, навіть якщо результат уже є")] = False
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


async def get_job_or_404(job_id: Annotated[str, Path(description="job_id збору або аналізу")], redis: RedisDep) -> str:
    """До потоку: немає задачі — чесний 404, поки статус ще можна вибрати."""
    if await JobStore(redis).get(job_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"задачі {job_id} немає")
    return job_id


JOB_EVENTS_DOC = """Перебіг фонової задачі (збору або аналізу) — **Server-Sent Events** замість опитування статусу.

- `progress` — стан змінився; `data` — той самий `JobStatus`, що й у `GET …/jobs/{job_id}`, повний, а не різниця;
- `done` — задача закінчилась (`status`: `done` або `failed`); після неї потік закривається — закрий і клієнт;
- `error` — статусу вже немає в Redis.

`id` події — позначка стану (`running:3`). Після обриву надішли її в заголовку `Last-Event-ID`: стан, який ти вже
бачив, не прийде вдруге. Поки нічого не змінюється, раз на 15 с приходить коментар `: ping`. Потік триває не довше
15 хвилин. **Доступ:** токен адміна.
"""


@app.get("/api/jobs/{job_id}/events", response_class=EventSourceResponse, tags=["scrape", "analyze"],
         summary="Перебіг фонової задачі (SSE)", description=JOB_EVENTS_DOC, dependencies=[AdminDep],
         responses={**ADMIN_ONLY, 404: SCRAPE_JOB_NOT_FOUND})
async def stream_job(job_id: Annotated[str, Depends(get_job_or_404)], redis: RedisDep,
                     last_event_id: Annotated[str | None, Header(description="id останньої отриманої події")] = None
                     ) -> AsyncIterable[ServerSentEvent]:
    async for event in job_events(job_id, redis, last_event_id):
        yield event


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
    if new:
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


class TickReport(BaseModel):
    """Що зробив один оберт розкладу."""
    tasks: dict[str, bool] = Field(description="назва задачі → чи обійшлося без помилки",
                                   examples=[{"Collector": True, "MorningDigest": True}])


TICK_DOC = """Один оберт розкладу за запитом зовні. Потрібен там, де застосунок засинає без трафіку: розклад у процесі тоді
спить разом із ним, і ні збору новин, ні ранкового дайджесту немає.

Підпис — той самий, що в `POST /api/webhooks/scrape`. Відповідь приходить **після** роботи, а не до неї: копії
застосунку живуть, доки є запити, тож уся робота вкладається в сам запит.

- кожна задача сама вирішує, чи пора: збирач — раз на `SCRAPE_INTERVAL_MINUTES`, дайджест — раз на день о своїй годині;
- тож викликати частіше, ніж треба, безпечно; рідше ніж раз на годину — ні: чат, чия година минула, дайджесту не отримає;
- помилка однієї задачі не зупиняє решту: у відповіді вона `false`, подробиці — в журналі.
"""


@app.post("/api/webhooks/tick", response_model=TickReport, tags=["webhooks"], summary="Один оберт розкладу",
          description=TICK_DOC,
          responses={401: error_doc("Немає заголовків підпису, підпис не збігається або запит старший за 5 хвилин.",
                                    "підпис не збігається"),
                     409: error_doc("Доставку з цим `X-Webhook-Delivery` уже прийнято.", "цю доставку вже прийнято"),
                     413: BODY_TOO_LARGE,
                     503: error_doc("Webhook вимкнено: на сервері не задано `WEBHOOK_SECRET`.",
                                    "webhook вимкнено: задай WEBHOOK_SECRET")})
async def tick(request: Request, redis: RedisDep, secret: Annotated[bytes, Depends(get_webhook_secret)]) -> TickReport:
    try:
        delivery = verify_signature(secret, request.headers, await request.body())
    except WebhookRejected as error:
        raise HTTPException(error.status_code, detail=str(error)) from error
    if await claim_delivery(redis, delivery, "tick") is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="цю доставку вже прийнято")
    return TickReport(tasks=await run_due(request.app.state.schedule))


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


# ---------------------------------------------------------------------------
# Крок 9: бот-фронтенд — що потрібно людям і боту
# ---------------------------------------------------------------------------

def get_llm_optional(request: Request) -> LLMClient | None:
    """Клієнт LLM або None: функції для людей не падають 503, а чесно кажуть «аналіз вимкнено»."""
    llm: LLMClient | None = request.app.state.llm
    return llm


LLMOptionalDep = Annotated[LLMClient | None, Depends(get_llm_optional)]


class FeaturesOut(BaseModel):
    analysis: bool = Field(description="чи є справжня модель: аналіз, «простіше», питання, теми в дайджесті")
    provider: str | None = Field(description="який провайдер: gemini, claude, anthropic; null — немає")
    note: str | None = Field(default=None, description="чому аналізу немає і як увімкнути")
    webapp: bool = Field(description="чи задано WEBAPP_URL (кнопка Mini App у боті)")


FEATURES_DOC = """Що зараз уміє сервер — щоб клієнт (бот, Mini App) показав людині кнопки чесно.

`analysis` — чи є справжня мовна модель. Без ключа (`GEMINI_API_KEY`) або з `LLM_PROVIDER=fake` — `false`, а `note`
пояснює, як увімкнути: FakeLLM лише повторює заголовок, і показувати це як «аналіз» не можна.
"""


@app.get("/api/features", response_model=FeaturesOut, tags=["assist"], summary="Що вміє сервер",
         description=FEATURES_DOC)
async def features(request: Request, llm: LLMOptionalDep) -> FeaturesOut:
    real = is_real_llm(llm)
    return FeaturesOut(analysis=real, provider=llm.name if real and llm is not None else None,
                       note=None if real else ANALYSIS_OFF, webapp=request.app.state.webapp_url is not None)


DIGEST_DOC = """«Головне зараз»: останні новини українською (`limit`, за замовчуванням 10), проаналізовані — за темами
(`groups`, більші теми вище, «Інше» — останнє), решта — у `headlines`. `pending` — id новин без аналізу: клієнт може
проаналізувати їх (`POST /api/news/{news_id}/analyze`) і запитати дайджест ще раз.

Без справжньої моделі (`analysis: false`) тем немає зовсім: лише `headlines` і `note` — як увімкнути аналіз.
Дайджест лише читає базу й нічого не змінює. Той самий дайджест бот надсилає щоранку («⏰ Щодня о 9:00»).
"""


@app.get("/api/digest", response_model=Digest, tags=["assist"], summary="Дайджест за темами", description=DIGEST_DOC)
async def digest(repo: RepoDep, llm: LLMOptionalDep,
                 limit: Annotated[int, Query(ge=1, le=30, description="скільки останніх новин розглянути")] = 10) -> Digest:
    return await build_digest(repo, is_real_llm(llm), ANALYSIS_OFF, limit)


class ExplainOut(BaseModel):
    news_id: int = Field(description="id новини")
    analysis: bool = Field(description="чи є справжня модель; false — тексту немає, див. note")
    text: str | None = Field(default=None, description="два прості речення про новину")
    note: str | None = Field(default=None, description="чому пояснення немає")
    source: Literal["cache", "llm"] | None = Field(default=None, description="cache — з Redis; llm — новий виклик")


EXPLAIN_DOC = """«Поясни простіше»: модель переказує новину двома короткими реченнями без термінів.

Результат кешується в Redis на тиждень за хешем заголовка (`source: cache` — без нового виклику моделі). Без справжньої
моделі — `200` з `analysis: false` і `note`, як увімкнути (а не вигаданий текст).

**Ліміт:** разом з аналізом — 10 запитів за 60 с (через бота — на людину). **Доступ:** токен адміна, бота або людини з
Mini App.
"""


@app.post("/api/news/{news_id}/explain", response_model=ExplainOut, tags=["assist"], summary="Поясни простіше",
          description=EXPLAIN_DOC, dependencies=[ReaderDep],
          responses={**READER_ONLY, 404: NEWS_NOT_FOUND, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED})
async def explain_news(row: RowDep, llm: LLMOptionalDep, redis: RedisDep) -> ExplainOut:
    if llm is None or not is_real_llm(llm):
        return ExplainOut(news_id=row.id, analysis=False, note=ANALYSIS_OFF)
    result, cached = await assist.explain(row.title, GuardedLLM(llm, CircuitBreaker(redis)), redis)
    return ExplainOut(news_id=row.id, analysis=True, text=result.text, source="cache" if cached else "llm")


class AskIn(BaseModel):
    question: str = Field(min_length=3, max_length=300, examples=["Що з курсом гривні?"])


class AskResponse(BaseModel):
    analysis: bool = Field(description="чи відповідала модель; false — лише знайдені новини й note")
    answer: str | None = Field(default=None, description="відповідь моделі за знайденими новинами")
    note: str | None = Field(default=None, description="чому відповіді моделі немає")
    sources: list[NewsOut] = Field(description="новини, на які спирається відповідь (або знайдені, якщо моделі немає)")
    web: list[WebItem] = Field(default_factory=list, description="крок 9: статті з мережі, на які спирається відповідь "
                                                                 "(або знайдені, якщо моделі немає)")
    web_status: WebStatus = Field("skipped", description="пошук у мережі: як у `GET /api/search`")


ASK_DOC = """«Запитай про новини»: сервер шукає в заголовках слова з питання (`бюджетом` → `бюдже…`), і модель відповідає
**лише** за знайденими новинами, називаючи їх id. Посилання на джерела (`sources`) бере сервер з бази, а не модель.

Крок 9: знайшлося менше 3 новин — сервер шукає ще й у мережі (як `GET /api/search`), і модель відповідає зі свіжих
статей, з посиланнями в `web`. Нічого не знайшлося ніде — відповідь без виклику моделі. Без справжньої моделі —
`analysis: false`, `note` і знайдені новини та статті. Відповідь кешується в Redis на 10 хвилин.

**Ліміт:** разом з аналізом — 10 запитів за 60 с (через бота — на людину). **Доступ:** токен адміна, бота або людини з
Mini App.
"""


NOTHING_FOUND: dict[str, str] = {
    "off": "У зібраних новинах про це нічого немає.",
    "empty": "Ні в зібраних новинах, ні в мережі про це нічого не знайшлося.",
    "failed": "У зібраних новинах про це нічого немає, а пошук у мережі зараз не відповідає — спробуй пізніше.",
    "limited": "У зібраних новинах про це нічого немає; пошук у мережі — трохи згодом (ліміт пошуків).",
}


@app.post("/api/ask", response_model=AskResponse, tags=["assist"], summary="Питання до новин", description=ASK_DOC,
          dependencies=[ReaderDep],
          responses={**READER_ONLY, 413: BODY_TOO_LARGE, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED})
async def ask_news(body: AskIn, request: Request, repo: RepoDep, llm: LLMOptionalDep,
                   redis: RedisDep) -> AskResponse:
    rows = await repo.search_any(assist.question_words(body.question))
    web = WebResult(status="skipped")
    if len(rows) < WEB_THRESHOLD:                            # у базі замало — свіжі статті з мережі
        web = await web_lookup(request, redis, body.question.strip().rstrip("?").strip())
    if llm is None or not is_real_llm(llm):
        return AskResponse(analysis=False, note=ANALYSIS_OFF, sources=[NewsOut.model_validate(row) for row in rows[:5]],
                           web=web.items, web_status=web.status)
    if not rows and not web.items:
        return AskResponse(analysis=True, answer=NOTHING_FOUND.get(web.status, NOTHING_FOUND["off"]),
                           sources=[], web_status=web.status)
    answer = await assist.ask(body.question, rows, GuardedLLM(llm, CircuitBreaker(redis)), redis, web.items)
    by_id = {row.id: row for row in rows}
    return AskResponse(analysis=True, answer=answer.answer,
                       sources=[NewsOut.model_validate(by_id[i]) for i in answer.sources if i in by_id],
                       web=[web.items[-i - 1] for i in answer.sources if -len(web.items) <= i < 0],
                       web_status=web.status)


# --- пошук з варіантами слів і в мережі (крок 9) ---------------------------------------

async def web_lookup(request: Request, redis: Redis, q: str) -> WebResult:
    """Пошук у мережі з лімітом на людину (`LIMITS["web"]`). Вимкнено (WEB_SEARCH=off) — статус off."""
    fetch = getattr(request.app.state, "web_fetch", None)
    if fetch is None:
        return WebResult(status="off")
    limit, window = LIMITS["web"]
    try:
        allowed, _, _ = await RateLimiter(redis, limit=limit, window=window).hit(rate_client(request), "web")
    except RedisError as error:                  # та сама політика, що в rate_limit: fail-open з попередженням
        logger.warning("rate limit web: Redis недоступний (%s) — пошук без ліміту", error)
        allowed = True
    if not allowed:
        return WebResult(status="limited")
    return await web_search(q, redis, fetch)


class SearchOut(BaseModel):
    query: str = Field(description="запит, як його надіслали")
    variants: list[str] = Field(description="що шукали насправді: основи слів, написання зі словника й від моделі")
    items: list[NewsOut] = Field(description="новини з бази, спершу найновіші")
    web: list[WebItem] = Field(description="статті з мережі (Google Новини) — не з бази, без id")
    web_status: WebStatus = Field(description="off — пошук у мережі вимкнено (WEB_SEARCH=off) або не просили "
                                              "(web=false); skipped — у базі вистачило; ok / empty — знайдено / "
                                              "нічого; failed — мережа не відповіла; limited — ліміт пошуків")


SEARCH_DOC = """Пошук для людей (бот, Mini App): спершу в базі, а коли там менше 3 новин — ще й у мережі.

У базі шукаємо без урахування регістру будь-якої абетки, у заголовку, оригіналі, підсумку й ключових словах; за
**основою** слова (`біткоїн` знайде «біткоїна», «Біткоїну») і за іншими написаннями: невеликий вбудований словник
(`біткоїн` → bitcoin, BTC, биткоин), а коли знайшлося менше 3 і є справжня модель — ще й її варіанти (кеш у Redis на
тиждень). Що саме шукали — у `variants`.

`web=true` (за замовчуванням) і в базі менше 3 — запит до RSS пошуку Google Новин через `safe_fetch` (кеш 10 хвилин,
ліміт — 10 пошуків у мережі за 60 с на людину, `WEB_RATE_LIMIT`). Результати — у `web`, у базу їх не пишемо.
Мережа не відповіла — `web_status: failed` (а не порожня відповідь без пояснень).

- `q` — від 2 до 60 символів; `limit` — 1–50 новин з бази (за замовчуванням 10).

**Доступ:** токен адміна, бота або людини з Mini App — бо цей пошук іде в мережу й до моделі. Просто пошук у базі
без токена — `GET /api/news/search`.
"""


@app.get("/api/search", response_model=SearchOut, tags=["news"], summary="Пошук (база + мережа)",
         description=SEARCH_DOC, dependencies=[ReaderDep], responses=READER_ONLY)
async def search(
    request: Request, repo: RepoDep, llm: LLMOptionalDep, redis: RedisDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово чи кілька слів")],
    limit: Annotated[int, Query(ge=1, le=50, description="скільки новин з бази віддати")] = 10,
    web: Annotated[bool, Query(description="шукати в мережі, якщо в базі менше 3")] = True,
) -> SearchOut:
    query = expand(q)
    rows = await repo.search(query, limit, newest=True) if not query.empty else []
    if len(rows) < WEB_THRESHOLD and (extra := await llm_variants(q, llm, redis)):
        query = expand(q, extra)
        rows = await repo.search(query, limit, newest=True)
    result = WebResult(status="off" if not web else "skipped")
    if web and len(rows) < WEB_THRESHOLD:
        result = await web_lookup(request, redis, q)
    return SearchOut(query=q, variants=query.variants(), items=[NewsOut.model_validate(row) for row in rows],
                     web=result.items, web_status=result.status)


# --- підписки й налаштування чату (лише бот) -----------------------------------

MAX_SUBSCRIPTIONS = 10
ChatId = Annotated[int, Path(description="id чату Telegram (групи — від'ємні, довші за 32 біти)")]


def get_subscriptions(session: SessionDep) -> SubscriptionRepository:
    return SubscriptionRepository(session)


SubscriptionsDep = Annotated[SubscriptionRepository, Depends(get_subscriptions)]


class SubscriptionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(description="id підписки: для DELETE")
    keyword: str = Field(description="слово (без регістру)")


class SubscribeIn(BaseModel):
    keyword: str = Field(max_length=100, examples=["бюджет"])


class SubscribeOut(SubscriptionOut):
    created: bool = Field(description="true — нова; false — така вже була")


BOT_ACCESS = """**Доступ:** лише Telegram-бот — токен ролі `bot`, який бот підписує сам ключем `JWT_SECRET`. Токен адміна
сюди не підходить (`403`): ці дані — від імені чату, а не адміністратора."""


@app.get("/api/subscriptions/{chat_id}", response_model=list[SubscriptionOut], tags=["bot"],
         summary="Підписки чату", dependencies=[BotDep], responses=BOT_ONLY,
         description="Слова, на які підписаний чат, за абеткою.\n\n" + BOT_ACCESS)
async def list_subscriptions(chat_id: ChatId, subscriptions: SubscriptionsDep) -> list[Any]:
    return list(await subscriptions.list_for_chat(chat_id))


@app.post("/api/subscriptions/{chat_id}", response_model=SubscribeOut, status_code=status.HTTP_201_CREATED,
          tags=["bot"], summary="Підписати чат на слово", dependencies=[BotDep],
          responses={**BOT_ONLY, 200: {"description": "Така підписка вже є (`created: false`).", "model": SubscribeOut},
                     409: error_doc("У чату вже 10 підписок.", "не більше 10 підписок"),
                     413: BODY_TOO_LARGE,
                     422: error_doc("Не одне слово 2–40 символів.", "одне слово, 2–40 літер")},
          description="Тіло: `{\"keyword\": \"Бюджет\"}`. Слово зберігається без регістру; одне слово 2–40 символів "
                      "(літери, цифри, апостроф, дефіс), інакше `422`. Нова — `201`, вже була — `200`. Після "
                      "кожного збору бот повідомить про новини, у заголовку яких є слово, що починається з цього.\n\n"
                      + BOT_ACCESS)
async def subscribe_chat(chat_id: ChatId, body: SubscribeIn, subscriptions: SubscriptionsDep,
                         response: Response) -> SubscribeOut:
    keyword = normalize_keyword(body.keyword)
    if keyword is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="одне слово, 2–40 літер")
    current = await subscriptions.list_for_chat(chat_id)
    existing = [row for row in current if row.keyword == keyword]
    if existing:
        response.status_code = status.HTTP_200_OK
        return SubscribeOut(id=existing[0].id, keyword=keyword, created=False)
    if len(current) >= MAX_SUBSCRIPTIONS:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"не більше {MAX_SUBSCRIPTIONS} підписок")
    await subscriptions.subscribe(chat_id, keyword)
    created = [row for row in await subscriptions.list_for_chat(chat_id) if row.keyword == keyword]
    return SubscribeOut(id=created[0].id, keyword=keyword, created=True)


@app.delete("/api/subscriptions/{chat_id}/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["bot"],
            summary="Скасувати підписку", dependencies=[BotDep],
            responses={**BOT_ONLY, 404: error_doc("У цього чату такої підписки немає.", "підписки 7 немає")},
            description="Видаляє підписку за id — лише свого чату: чужу підписку з тим самим id не видалить (`404`).\n\n"
                        + BOT_ACCESS)
async def unsubscribe_chat(chat_id: ChatId, subscription_id: Annotated[int, Path(description="id підписки")],
                           subscriptions: SubscriptionsDep) -> Response:
    if await subscriptions.unsubscribe_id(chat_id, subscription_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"підписки {subscription_id} немає")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- теми своїми словами («Тиша замість потоку») --------------------------------------------------------

class TopicIn(BaseModel):
    text: str = Field(min_length=3, max_length=200, description="тема своїми словами",
                      examples=["ціни на пальне й тарифи на світло"])

    @field_validator("text")
    @classmethod
    def one_line(cls, value: str) -> str:
        return " ".join(value.split())


class TopicOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(description="id теми")
    text: str = Field(description="тема, як її написала людина")
    keywords: list[str] = Field(description="основи слів-фільтра: новина без жодної з них моделі не показується")


class TopicCreated(TopicOut):
    created: bool = Field(description="false — така тема в чату вже є")
    smart: bool = Field(description="чи допомогла модель з ключовими словами; false — лише слова самої теми")


def get_topics(session: SessionDep) -> TopicRepository:
    return TopicRepository(session)


TopicsDep = Annotated[TopicRepository, Depends(get_topics)]
TOPICS_DOC = """Тема своїми словами замість одного слова: «ціни на пальне й тарифи на світло».

Як працює: коли тему створено, з неї **один раз** витягуються основи ключових слів (модель додає синоніми; без
моделі — слова самої теми). Після кожного збору новини без жодного збігу відкидаються без моделі; решту — до
15 на тему — модель перевіряє одним викликом (не більше 10 викликів за збір на всі теми). Немає моделі (чи
`LLM_PROVIDER=fake`) — надходять усі збіги фільтра. Чат отримує одне повідомлення на тему; та сама подія з
кількох сайтів — одним рядком.
"""


@app.get("/api/subscriptions/{chat_id}/topics", response_model=list[TopicOut], tags=["bot"],
         summary="Теми чату", dependencies=[BotDep], responses=BOT_ONLY,
         description=TOPICS_DOC + "\n\n" + BOT_ACCESS)
async def list_topics(chat_id: ChatId, topics: TopicsDep) -> list[TopicRow]:
    return await topics.list_for_chat(chat_id)


@app.post("/api/subscriptions/{chat_id}/topics", response_model=TopicCreated, status_code=status.HTTP_201_CREATED,
          tags=["bot"], summary="Підписати чат на тему своїми словами", dependencies=[BotDep],
          responses={**BOT_ONLY, 200: {"description": "Така тема вже є (`created: false`).", "model": TopicCreated},
                     409: error_doc(f"У чату вже {MAX_TOPICS} тем.", f"не більше {MAX_TOPICS} тем"),
                     413: BODY_TOO_LARGE,
                     422: error_doc("У темі немає жодного слова, за яким шукати.", "напиши тему словами")},
          description="Тіло: `{\"text\": \"ціни на пальне\"}` (3–200 символів). Нова — `201`, вже була — `200`.\n\n"
                      + TOPICS_DOC + "\n\n" + BOT_ACCESS)
async def create_topic(chat_id: ChatId, body: TopicIn, topics: TopicsDep, llm: LLMOptionalDep,
                       response: Response) -> TopicCreated:
    current = await topics.list_for_chat(chat_id)
    if (same := next((row for row in current if row.text == body.text), None)) is not None:
        response.status_code = status.HTTP_200_OK
        return TopicCreated(id=same.id, text=same.text, keywords=same.keywords, created=False, smart=False)
    if len(current) >= MAX_TOPICS:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"не більше {MAX_TOPICS} тем")
    keywords, smart = await topic_keywords(body.text, llm)
    if not keywords:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail="напиши тему словами")
    row = await topics.create(chat_id, body.text, keywords)
    return TopicCreated(id=row.id, text=row.text, keywords=row.keywords, created=True, smart=smart)


@app.delete("/api/subscriptions/{chat_id}/topics/{topic_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["bot"],
            summary="Скасувати тему", dependencies=[BotDep],
            responses={**BOT_ONLY, 404: error_doc("У цього чату такої теми немає.", "теми 3 немає")},
            description="Видаляє тему за id — лише свого чату (чужа → `404`).\n\n" + BOT_ACCESS)
async def delete_topic(chat_id: ChatId, topic_id: Annotated[int, Path(description="id теми")],
                       topics: TopicsDep) -> Response:
    if await topics.remove(chat_id, topic_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"теми {topic_id} немає")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# --- події («Одна подія — одна картка») ------------------------------------------------------------------

class EventMember(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(description="id новини")
    title: str = Field(description="заголовок — як його написав цей сайт")
    url: str = Field(description="посилання")
    source: str = Field(description="домен джерела")


class EventOut(NewsOut):
    event_id: int = Field(description="id події: id першої новини події")
    size: int = Field(description="скільки новин (джерел) у події")
    sources: list[str] = Field(description="домени всіх джерел події без повторів")
    also: list[EventMember] = Field(description="інші новини тієї самої події — інші сайти, інші заголовки")


EVENTS_DOC = """Стрічка подій: та сама новина з кількох сайтів — **одна** картка. З кожної події — найновіша
новина, а в `also` — інші джерела з їхніми заголовками (де сайти пишуть по-різному).

Як новини потрапляють в одну подію (після кожного збору): та сама мова, зібрані протягом 48 годин, схожість
заголовків (частка спільних основ слів) від 0.5; сумнівні пари (0.3–0.5) перевіряє модель, якщо вона є, — не
більше 5 питань за збір. Без моделі сумнівна пара — дві події.

Параметри — як у `GET /api/news`: `lang`, `ai_category`, `skip`, `limit` (1–50). Спершу найновіші.
Крок 9: `group` — сайти якої групи реєстру: `ua` (українські), `world` (BBC, Guardian, DW, Euronews, Al Jazeera,
NPR), `crypto` (CoinDesk, Cointelegraph). Перекладені заголовки світових стрічок мають `lang: uk` і
`original_title`; без моделі — `lang: en`.
"""


def event_out(lead: NewsRow, members: Sequence[NewsRow]) -> EventOut:
    others = [row for row in members if row.id != lead.id]
    sources = list(dict.fromkeys(row.source for row in [lead, *others]))
    return EventOut.model_validate({**NewsOut.model_validate(lead).model_dump(), "event_id": lead.event_id or lead.id,
                                    "size": len(others) + 1, "sources": sources,
                                    "also": [EventMember.model_validate(row) for row in others]})


@app.get("/api/events", response_model=list[EventOut], tags=["events"], summary="Стрічка подій",
         description=EVENTS_DOC)
async def list_events(
    repo: RepoDep,
    skip: Annotated[int, Query(ge=0, description="скільки подій пропустити")] = 0,
    limit: Annotated[int, Query(ge=1, le=50, description="скільки подій віддати")] = 10,
    lang: Annotated[Lang | None, Query(description="мова заголовка; не задано — усі")] = None,
    ai_category: Annotated[Topic | None, Query(description="тема за аналізом LLM")] = None,
    group: Annotated[Group | None, Query(description="крок 9: " + ", ".join(f"{k} — {v}" for k, v in GROUPS.items()))] = None,
) -> list[EventOut]:
    leads = await repo.find_events(skip=skip, limit=limit, lang=lang or "", ai_category=ai_category or "",
                                   group=group)
    members = await repo.event_members(row.event_id or row.id for row in leads)
    return [event_out(row, members[row.event_id or row.id]) for row in leads]


@app.get("/api/news/{news_id}/event", response_model=EventOut, tags=["events"], summary="Подія новини",
         description="Новина `news_id` і решта новин тієї самої події (`also`). Немає новини → `404`.",
         responses={404: NEWS_NOT_FOUND})
async def news_event(row: RowDep, repo: RepoDep) -> EventOut:
    key = row.event_id or row.id
    return event_out(row, (await repo.event_members([key]))[key])




# --- «Головне зараз» і «Що кажуть джерела» (Mini App) ------------------------------------------------------

class EventSummary(BaseModel):
    event_id: int = Field(description="id події: id її першої новини")
    title: str = Field(description="один заголовок події: українською, з описом від моделі, найсвіжіший")
    url: str = Field(description="посилання на новину з цим заголовком")
    lang: str = Field(description="мова заголовка: en — світова новина без перекладу (моделі немає)")
    about: str | None = Field(description="одним рядком: опис моделі, підсумок аналізу або опис зі стрічки; "
                                          "null — немає")
    sources: list[str] = Field(description="різні джерела за назвою сайту, у порядку першої новини")
    source_count: int = Field(description="скільки різних джерел")
    size: int = Field(description="скільки новин (повідомлень) у події")
    first_at: datetime = Field(description="коли зібрано перше повідомлення")
    last_at: datetime = Field(description="коли зібрано останнє повідомлення")
    regions: list[Group] = Field(description="групи сайтів: ua — українські, world — світові, crypto; "
                                             "ua + world — пишуть і українські, і закордонні медіа")
    score: float = Field(description="вага: різні джерела × свіжість (половина за кожну добу без нових повідомлень)")
    topic: str | None = Field(default=None, description="тема (ai_category) з аналізу новин події; null — не аналізували")
    tone: str | None = Field(default=None, description="тон: з аналізу події, інакше з аналізу її новин")
    why: str | None = Field(default=None, description="«чому це важливо» з готового аналізу події; null — аналізу ще "
                                                      "немає (його рахує збирач для головних подій або POST …/analysis)")


class TopEvents(BaseModel):
    hours: int = Field(description="за скільки годин")
    events: list[EventSummary] = Field(description="події з двох і більше джерел, за вагою")
    more: list[EventSummary] = Field(description="«Ще новини»: з одного джерела, спершу найсвіжіші")


class EventReport(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int = Field(description="id новини")
    title: str
    url: str
    source: str = Field(description="домен")
    source_name: str = Field("", description="назва сайту")
    lang: str
    original_title: str | None = None
    lead: str | None = Field(default=None, description="опис зі стрічки сайту")
    brief: str | None = Field(default=None, description="опис одним реченням від моделі")
    scraped_at: datetime = Field(description="коли зібрано (UTC)")

    @field_validator("lead", "brief", mode="before")
    @classmethod
    def empty_is_null(cls, value: Any) -> Any:
        return value or None

    @field_validator("scraped_at")
    @classmethod
    def utc(cls, value: datetime) -> datetime:
        """SQLite віддає час без поясу — у JSON має бути «+00:00», інакше браузер прочитає його як місцевий."""
        return events.aware(value)


class EventDetail(EventSummary):
    reports: list[EventReport] = Field(description="хронологія: усі повідомлення події, від першого")


def event_summary(event: events.RankedEvent, ready: assist.EventAnalysis | None = None) -> EventSummary:
    main = events.headline(event.rows)
    topics = Counter(row.ai_category for row in event.rows if row.ai_category)
    tones = Counter(row.sentiment for row in event.rows if row.sentiment)
    return EventSummary(event_id=event.key, title=main.title, url=main.url, lang=main.lang,
                        about=ready.gist if ready else events.one_liner(event.rows, main), sources=event.sources,
                        source_count=len(event.sources), size=len(event.rows), first_at=event.first,
                        last_at=event.last, regions=events.regions(event.rows), score=event.score,
                        topic=topics.most_common(1)[0][0] if topics else None,
                        tone=ready.tone if ready else (tones.most_common(1)[0][0] if tones else None),
                        why=ready.why if ready else None)


async def summaries(redis: Redis, ranked: Sequence[events.RankedEvent]) -> list[EventSummary]:
    """Зведення подій + готовий аналіз з кешу (одним MGET, без виклику моделі)."""
    ready = await assist.cached_events(redis, [assist.event_input(event.rows) for event in ranked])
    return [event_summary(event, found) for event, found in zip(ranked, ready, strict=True)]


TOP_DOC = """«Головне зараз»: не заголовки, а **події** — та сама новина з кількох сайтів одна (див. `GET /api/events`).

Беремо події, у яких за останні `hours` годин (1–48, за замовчуванням 24) з'явилося хоч одне повідомлення, і
рахуємо вагу: **скільки різних джерел** пише про подію × свіжість (вага зменшується вдвічі за кожну добу від
останнього повідомлення). `events` — події з двох і більше джерел за вагою (`limit`, 1–30); `more` — «Ще новини» з
одного джерела, спершу найсвіжіші (`more`, 0–50).

Джерела рахуються за сайтом: bbc.com і bbc.co.uk — одне «BBC News». `regions` — чиї медіа пишуть: `ua` і `world`
разом — і українські, і закордонні. Модель не викликається: це лише база. Якщо аналіз події вже готовий (збирач
рахує його для головних подій), `about` — його суть, `why` — «чому це важливо», `tone` — тон.
"""


@app.get("/api/events/top", response_model=TopEvents, tags=["events"], summary="Головне зараз", description=TOP_DOC)
async def top_events(
    repo: RepoDep,
    redis: RedisDep,
    hours: Annotated[int, Query(ge=1, le=48, description="за скільки останніх годин")] = 24,
    limit: Annotated[int, Query(ge=1, le=30, description="скільки подій з кількох джерел")] = 15,
    more: Annotated[int, Query(ge=0, le=50, description="скільки новин з одного джерела")] = 20,
) -> TopEvents:
    keys = await repo.event_keys_since(timedelta(hours=hours))
    ranked = events.rank(await repo.event_members(keys), datetime.now(timezone.utc))
    multi = [event for event in ranked if len(event.sources) >= 2][:limit]
    single = sorted((event for event in ranked if len(event.sources) < 2), key=lambda event: -event.last.timestamp())
    return TopEvents(hours=hours, events=await summaries(redis, multi), more=await summaries(redis, single[:more]))


EVENT_NOT_FOUND = error_doc("Події з таким `event_id` немає (event_id — id першої новини події).", "події 42 немає")


async def event_rows(event_id: int, repo: NewsRepository) -> list[NewsRow]:
    rows = (await repo.event_members([event_id]))[event_id]
    if not rows:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"події {event_id} немає")
    return rows


EventIdPath = Annotated[int, Path(description="id події: `event_id` з `GET /api/events/top`")]


@app.get("/api/events/{event_id}", response_model=EventDetail, tags=["events"], summary="Подія: хронологія",
         responses={404: EVENT_NOT_FOUND},
         description="Подія і всі її повідомлення від першого (`reports`): джерело, час, заголовок, опис. "
                     "Те саме зведення, що в `GET /api/events/top`. Модель не викликається.")
async def event_detail(event_id: EventIdPath, repo: RepoDep, redis: RedisDep) -> EventDetail:
    rows = await event_rows(event_id, repo)
    event = events.rank({event_id: rows}, datetime.now(timezone.utc))[0]
    reports = [EventReport.model_validate(row).model_copy(update={"source_name": site_name(row.source)})
               for row in event.rows]
    summary = (await summaries(redis, [event]))[0]
    return EventDetail(**summary.model_dump(), reports=reports)


class DiffOut(BaseModel):
    point: str = Field(description="у чому розходяться джерела або що повідомляють лише деякі")
    sources: list[str] = Field(description="назви саме тих джерел, яких стосується пункт")


class AnalysisSource(BaseModel):
    n: int = Field(description="номер джерела в запиті до моделі")
    name: str = Field(description="назва сайту")
    title: str
    url: str


class EventAnalysisOut(BaseModel):
    event_id: int
    ready: bool = Field(description="чи є аналіз (GET — лише готовий з кешу; POST — порахує, якщо є модель)")
    note: str | None = Field(default=None, description="чому аналізу немає")
    gist: str | None = Field(default=None, description="суть події: 1–2 речення")
    why: str | None = Field(default=None, description="чому це важливо")
    who: str | None = Field(default=None, description="кого стосується")
    next: str | None = Field(default=None, description="що може бути далі — ОЦІНКА моделі з текстів, а не факт")
    tone: str | None = Field(default=None, description="тон подачі: позитивна, нейтральна або негативна")
    actors: list[str] = Field(default_factory=list, description="люди й організації, названі в повідомленнях")
    compare_note: str | None = Field(default=None, description="чому порівняння джерел немає (одне джерело)")
    agree: list[str] = Field(default_factory=list, description="що підтверджують усі джерела")
    differ: list[DiffOut] = Field(default_factory=list, description="де джерела розходяться / що лише в деяких")
    unknown: list[str] = Field(default_factory=list, description="чого з повідомлень ще не видно")
    sources: list[AnalysisSource] = Field(default_factory=list, description="які повідомлення бачила модель")
    source: Literal["cache", "llm"] | None = Field(default=None, description="cache — з Redis; llm — новий виклик")


ONE_SOURCE = "Про цю подію поки пише лише одне джерело — порівнювати нема з чим."
NOT_READY = "Аналізу цієї події ще немає — його можна попросити (POST, потрібен токен)."

ANALYSIS_DOC = """«🧠 Аналіз події» і «🔍 Що кажуть джерела» — **один** виклик моделі. Вона бачить лише заголовки й описи
повідомлень події (перше повідомлення кожного сайту, до 8) і повертає JSON за схемою, який перевіряє Pydantic:
`gist` — суть, `why` — чому це важливо, `who` — кого стосується, `next` — що може бути далі (**оцінка**, а не факт),
`tone`, `actors` — люди й організації з текстів; `agree` / `differ` (з назвами джерел) / `unknown` — порівняння
джерел. Промпт забороняє додавати факти, яких у текстах немає; назви джерел за номерами підставляє сервер.

Кеш у Redis на 3 доби за «версією» події — набором сайтів і їхніх перших повідомлень: ще одна замітка того самого
сайту не оплачує новий виклик, новий сайт — так. Для головних подій аналіз заздалегідь рахує збирач.
Одне джерело — аналіз є, порівняння немає (`compare_note`).
"""


def analysis_out(event_id: int, rows: Sequence[NewsRow], result: assist.EventAnalysis | None, note: str | None = None,
                 source: Literal["cache", "llm"] | None = None) -> EventAnalysisOut:
    names = [site_name(row.source) for row in rows]
    shown = [AnalysisSource(n=n, name=name, title=row.title, url=row.url)
             for n, (row, name) in enumerate(zip(rows, names, strict=True), 1)]
    if result is None:
        return EventAnalysisOut(event_id=event_id, ready=False, note=note, sources=shown,
                                compare_note=ONE_SOURCE if len(rows) < 2 else None)
    return EventAnalysisOut(event_id=event_id, ready=True, gist=result.gist, why=result.why, who=result.who,
                            next=result.next, tone=result.tone, actors=result.actors, agree=result.agree,
                            unknown=result.unknown, compare_note=ONE_SOURCE if len(rows) < 2 else None,
                            differ=[DiffOut(point=point.point, sources=[names[n - 1] for n in point.sources])
                                    for point in result.differ],
                            sources=shown, source=source)


@app.get("/api/events/{event_id}/analysis", response_model=EventAnalysisOut, tags=["events"],
         summary="Готовий аналіз події", responses={404: EVENT_NOT_FOUND},
         description="Лише те, що вже пораховано (кеш): `ready: false` — аналізу ще немає. Модель **не** викликається, "
                     "тож токен не потрібен — так його бачить і звичайний браузер.\n\n" + ANALYSIS_DOC)
async def cached_event_analysis(event_id: EventIdPath, repo: RepoDep, redis: RedisDep) -> EventAnalysisOut:
    rows = assist.event_input(await event_rows(event_id, repo))
    found = await assist.cached_event(redis, rows)
    return analysis_out(event_id, rows, found, None if found else NOT_READY, "cache" if found else None)


@app.post("/api/events/{event_id}/analysis", response_model=EventAnalysisOut, tags=["assist"],
          summary="Аналіз події й порівняння джерел", dependencies=[ReaderDep],
          responses={**READER_ONLY, 404: EVENT_NOT_FOUND, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED},
          description=ANALYSIS_DOC + "\nБез моделі — `ready: false` і `note`, як увімкнути (готовий аналіз з кешу "
                      "віддається й тоді).\n\n**Ліміт:** разом з аналізом — 10 запитів за 60 с. **Доступ:** токен "
                      "адміна, бота або людини з Mini App.")
async def event_analysis(event_id: EventIdPath, repo: RepoDep, llm: LLMOptionalDep, redis: RedisDep) -> EventAnalysisOut:
    rows = assist.event_input(await event_rows(event_id, repo))
    if (found := await assist.cached_event(redis, rows)) is not None:
        return analysis_out(event_id, rows, found, source="cache")
    if llm is None or not is_real_llm(llm):
        return analysis_out(event_id, rows, None, ANALYSIS_OFF)
    result, cached = await assist.analyze_event(rows, GuardedLLM(llm, CircuitBreaker(redis)), redis)
    return analysis_out(event_id, rows, result, source="cache" if cached else "llm")


# --- «📊 Аналітика» і «🧭 Аналітичний підсумок» ---------------------------------------------------------------

ANALYTICS_DOC = """«📊 Аналітика» — **стан інформаційного поля** за заголовками зібраних джерел (`sources`), а не думка людей:
це не соцопитування. Лише з бази, **без** виклику моделі, тому публічно, як `GET /api/news/stats`.
`period`: `today` — від опівночі за Києвом, `7d` — останні 7 діб.

- `pulse` — «🌡 Пульс»: індекс настрою = (позитивні − негативні) / проаналізовані × 100, від −100 до +100;
  `sample` — на скількох новинах; менше 10 — `index: null` («замало даних»). `previous`/`change` — попередній
  період; `groups` — Україна / Світ / Крипто; `series` — індекс за кожен з 7 днів;
- `rising`, `falling` — теми й ключові слова, чия частка зросла / впала проти середньої за попередні дні
  (`base_days`, до 7; `delta` — у відсоткових пунктах; поріг — 3 новини); `new_terms` — слова, яких у базі не було;
  трендів немає, поки `base_days` < 2;
- `worries`, `hopes` — теми з найбільшою кількістю негативних / позитивних новин, з прикладами подій;
- `topics` — частки тем; `tone_by_topic`, `tone_by_group` — тон за темою і за групою сайтів;
- `mentions` — найчастіші ключові слова; `agenda` — події, про які пишуть і українські, і світові медіа,
  проти тих, що лише з одного боку; `hours` — 24 числа: новин за кожну годину доби за Києвом.

Минулі дні беруться зі знімків `analytics_days` (збирач пише їх раз на день), тож тренди переживають чистку старих
новин. Кеш у Redis (60 с) з версією новин: будь-який запис у новини — нові цифри. Тему й тон мають лише
проаналізовані новини (`analyzed` з `total`).
"""


@app.get("/api/analytics", response_model=analytics.Analytics, tags=["events"], summary="Аналітика",
         description=ANALYTICS_DOC)
async def get_analytics(session: SessionDep, cache: CacheDep,
                        period: Annotated[analytics.Period, Query(description="today — сьогодні; 7d — 7 днів")] = "today"
                        ) -> Response:
    day = datetime.now(timezone.utc).astimezone(analytics.KYIV).date().isoformat()   # нова доба — новий ключ
    key = await cache.key("analytics", {"period": period, "day": day})
    if (cached := await cache.get(key)) is not None:
        return cached_json(cached, "HIT")
    payload = (await analytics.build(session, period)).model_dump_json()
    await cache.set(key, payload)
    return cached_json(payload, "MISS")


class DaySummaryOut(BaseModel):
    period: analytics.Period
    day: str = Field(description="дата за Києвом: підсумок рахується раз на день і період")
    analysis: bool = Field(description="чи є підсумок моделі; false — див. note")
    note: str | None = None
    text: str | None = Field(default=None, description="4–6 речень: що відбувається і чому це важливо")
    state: str | None = Field(default=None, description="«стан і тренди»: тлумачення цифр Аналітики")
    watch: list[str] = Field(default_factory=list, description="3 речі, за якими стежити (оцінка, не факт)")
    dropped: int = Field(default=0, description="речень, відкинутих перевіркою: число, якого немає в даних")
    source: Literal["cache", "llm"] | None = None


NUMBERS_FAILED = "Підсумок моделі не пройшов перевірку цифр — дивись графіки нижче."


def summary_out(period: analytics.Period, day: str, result: assist.DaySummary,
                source: Literal["cache", "llm"]) -> DaySummaryOut:
    if not result.text and not result.state:
        return DaySummaryOut(period=period, day=day, analysis=False, note=NUMBERS_FAILED, dropped=result.dropped)
    return DaySummaryOut(period=period, day=day, analysis=True, text=result.text or None, state=result.state or None,
                         watch=result.watch, dropped=result.dropped, source=source)


NO_NEWS_YET = "За цей період новин ще немає."


async def day_data(session: AsyncSession, repo: NewsRepository, redis: Redis, period: analytics.Period,
                   now: datetime) -> str | None:
    """Головні події й цифри періоду одним текстом — дані для моделі; None — новин немає."""
    data = await analytics.build(session, period, now)
    if not data.total:
        return None
    start, _ = analytics.window(period, now)
    keys = await repo.event_keys_since(now - start)
    ranked = [event for event in events.rank(await repo.event_members(keys), now) if len(event.sources) >= 2][:8]
    tops = await summaries(redis, ranked)
    return analytics.summary_input(data, [(item.title, item.source_count, item.why) for item in tops])


SUMMARY_DOC = """«🧭 Аналітичний підсумок»: один виклик моделі на день (за Києвом) і період — далі з кешу. Модель бачить
головні події (з кількома джерелами й «чому важливо», якщо аналіз події вже є) і цифри `GET /api/analytics`: індекс
настрою, тренди, теми. `text` — що відбувається і чому це важливо, `state` — «стан і тренди», `watch` — 3 речі.

Числа перевіряє **код**, а не довіра до моделі: речення з числом, якого немає в даних, відкидаємо (`dropped`); якщо
не лишилось нічого — `analysis: false` і `note`. Промпт забороняє додавати факти. Без моделі — `analysis: false` і
`note`; графіки Аналітики від цього не залежать.

**Ліміт:** разом з аналізом — 10 запитів за 60 с. **Доступ:** токен адміна, бота або людини з Mini App.
"""


@app.post("/api/analytics/summary", response_model=DaySummaryOut, tags=["assist"], summary="Аналітичний підсумок",
          description=SUMMARY_DOC, dependencies=[ReaderDep],
          responses={**READER_ONLY, 429: ANALYZE_TOO_MANY, 502: LLM_FAILED})
async def analytics_summary(session: SessionDep, repo: RepoDep, llm: LLMOptionalDep, redis: RedisDep,
                            period: Annotated[analytics.Period, Query(description="today — сьогодні; 7d — 7 днів")] = "today"
                            ) -> DaySummaryOut:
    now = datetime.now(timezone.utc)
    day = now.astimezone(analytics.KYIV).date().isoformat()
    cached = await assist._cache_get(redis, assist.day_cache_key(period, day), assist.DaySummary)
    if cached is not None:
        return summary_out(period, day, cached, "cache")
    if llm is None or not is_real_llm(llm):
        return DaySummaryOut(period=period, day=day, analysis=False, note=ANALYSIS_OFF)
    if (text := await day_data(session, repo, redis, period, now)) is None:
        return DaySummaryOut(period=period, day=day, analysis=False, note=NO_NEWS_YET)
    result, hit = await assist.day_summary(text, period, day, GuardedLLM(llm, CircuitBreaker(redis)), redis)
    return summary_out(period, day, result, "cache" if hit else "llm")
class ChatSettingsIn(BaseModel):
    digest_enabled: bool = Field(description="надсилати ранковий дайджест")
    digest_hour: int = Field(9, ge=0, le=23, description="о котрій годині за Києвом, 0–23")


@dataclass
class SummaryPlan:
    """Усе, що потрібно потоку: готовий текст із кешу — або дані й модель."""
    key: str
    ready: DayText | None = None
    data: str = ""
    llm: LLMClient | None = None


async def plan_summary(session: SessionDep, repo: RepoDep, llm: LLMOptionalDep, redis: RedisDep,
                       period: Annotated[analytics.Period, Query(description="today — сьогодні; 7d — 7 днів")] = "today"
                       ) -> SummaryPlan:
    """Залежність, а не початок генератора: тут статус відповіді ще не відправлено, тож 404 і 503 — справжні.

    Сесія бази потрібна лише тут; `scope="function"` закриває її до першого байта потоку.
    """
    now = datetime.now(timezone.utc)
    key = day_text_key(period, now.astimezone(analytics.KYIV).date().isoformat())
    if (ready := await assist._cache_get(redis, key, DayText)) is not None:
        return SummaryPlan(key, ready=ready)
    if llm is None or not is_real_llm(llm):
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail=ANALYSIS_OFF)
    breaker = CircuitBreaker(redis)
    if wait := await breaker.retry_after():
        raise CircuitOpen(wait)                            # llm_error_handler → 503 з Retry-After
    if (data := await day_data(session, repo, redis, period, now)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_NEWS_YET)
    return SummaryPlan(key, data=data, llm=GuardedLLM(llm, breaker))


SUMMARY_STREAM_DOC = """Підсумок дня слово за словом — **Server-Sent Events**: перше слово видно, щойно модель його написала.

- `start` — починаємо писати: очисти екран (після обриву й повторного запиту текст іде спочатку);
- `delta` — `{"text": "…"}`, наступний шматок **чернетки**;
- `done` — `{"text": "…", "dropped": 0}`: повний текст після перевірки чисел — заміни ним чернетку. Готовий підсумок
  дня береться з кешу: тоді `done` — єдина подія;
- `error` — `{"detail": "…"}`: модель не змогла; код відповіді вже `200`, тож про збій каже лише ця подія.

Потік без `done` чи `error` — обірваний: запитай ще раз. **Ліміт:** разом з аналізом — 10 запитів за 60 с.
**Доступ:** токен адміна, бота або людини з Mini App.
"""


@app.post("/api/analytics/summary/stream", response_class=EventSourceResponse, tags=["assist"],
          summary="Підсумок дня потоком (SSE)", description=SUMMARY_STREAM_DOC, dependencies=[ReaderDep],
          responses={**READER_ONLY, 404: error_doc("За цей період новин немає.", NO_NEWS_YET), 429: ANALYZE_TOO_MANY})
async def stream_summary(plan: Annotated[SummaryPlan, Depends(plan_summary)], redis: RedisDep
                         ) -> AsyncIterable[ServerSentEvent]:
    if plan.ready is not None:
        yield ServerSentEvent(data=plan.ready, event="done")
    elif plan.llm is not None:
        async with aclosing(summary_events(plan.data, plan.key, plan.llm, redis)) as stream:
            async for event in stream:
                yield event


class ChatSettingsOut(ChatSettingsIn):
    model_config = ConfigDict(from_attributes=True)
    chat_id: int = Field(description="id чату Telegram")


@app.get("/api/chats/{chat_id}/settings", response_model=ChatSettingsOut, tags=["bot"],
         summary="Налаштування чату", dependencies=[BotDep], responses=BOT_ONLY,
         description="Ранковий дайджест чату: `digest_enabled` і `digest_hour` (за Києвом). Чат ще нічого не "
                     "налаштовував — значення за замовчуванням: вимкнено, 9:00.\n\n" + BOT_ACCESS)
async def get_chat_settings(chat_id: ChatId, session: SessionDep) -> ChatSettingsOut:
    row = await ChatSettingsRepository(session).get(chat_id)
    if row is None:
        return ChatSettingsOut(chat_id=chat_id, digest_enabled=False, digest_hour=9)
    return ChatSettingsOut.model_validate(row)


@app.put("/api/chats/{chat_id}/settings", response_model=ChatSettingsOut, tags=["bot"],
         summary="Змінити налаштування чату", dependencies=[BotDep], responses={**BOT_ONLY, 413: BODY_TOO_LARGE},
         description="Тіло: `{\"digest_enabled\": true, \"digest_hour\": 9}`. Ранковий дайджест надсилає цикл розкладу "
                     "API раз на день о цій годині (за Києвом). Година поза 0–23 → `422`.\n\n" + BOT_ACCESS)
async def put_chat_settings(chat_id: ChatId, body: ChatSettingsIn, session: SessionDep) -> ChatSettingsRow:
    return await ChatSettingsRepository(session).save(chat_id, body.digest_enabled, body.digest_hour)


# --- Mini App ------------------------------------------------------------------

WEBAPP_PAGE = FilePath(__file__).parent / "webapp" / "index.html"
WEBAPP_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://telegram.org; "
              "style-src 'self' 'unsafe-inline'; connect-src 'self' ws: wss:; img-src 'self' data:; "
              "frame-ancestors 'self' https://web.telegram.org https://*.telegram.org")


@app.get("/app", response_class=HTMLResponse, tags=["webapp"], summary="Сторінка Mini App",
         description="Одна HTML-сторінка: стрічка, пошук, картка з аналізом, живе оновлення через `/ws/news`. "
                     "У Telegram відкривається кнопкою «📱 Застосунок» (потрібен `WEBAPP_URL` з https://); "
                     "локально — у браузері.")
async def webapp_page() -> HTMLResponse:
    return HTMLResponse(WEBAPP_PAGE.read_text(encoding="utf-8"), headers={"Content-Security-Policy": WEBAPP_CSP})


@app.get("/", include_in_schema=False)
async def root_page() -> RedirectResponse:
    """Корінь сайту веде на Mini App: людина, що відкрила голу адресу, бачить стрічку, а не «Not Found»."""
    return RedirectResponse("/app")


class WebAppAuthIn(BaseModel):
    init_data: str = Field(max_length=4096, description="window.Telegram.WebApp.initData")


class WebAppAuthOut(BaseModel):
    access_token: str = Field(description="JWT ролі `user` для «Поясни простіше», «Запитати», аналізу")
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(description="секунд")
    user_id: int = Field(description="id користувача Telegram")
    first_name: str = Field(description="ім'я в Telegram")


WEBAPP_TOKEN_MINUTES = 60


@app.post("/api/webapp/auth", response_model=WebAppAuthOut, tags=["webapp"], summary="Вхід з Mini App (initData)",
          responses={401: error_doc("initData підроблений або застарів.", "підпис initData не збігається"),
                     413: BODY_TOO_LARGE,
                     503: error_doc("Бот вимкнений (немає BOT_TOKEN) або не задано JWT_SECRET.",
                                    "Mini App вимкнено: потрібні BOT_TOKEN і JWT_SECRET")},
          description="Telegram дає сторінці Mini App рядок `initData`, підписаний токеном бота. Сервер перевіряє "
                      "підпис (HMAC-SHA256, ключ — з `BOT_TOKEN`) і вік (не старший за добу) і видає JWT ролі `user` "
                      "на 60 хвилин. Без такої перевірки будь-хто назвався б будь-ким.")
async def webapp_auth(body: WebAppAuthIn, request: Request) -> WebAppAuthOut:
    telegram, admin = request.app.state.telegram, request.app.state.admin
    if telegram is None or admin is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Mini App вимкнено: потрібні BOT_TOKEN і JWT_SECRET")
    try:
        user = verify_init_data(body.init_data, telegram.token)
    except InitDataError as error:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(error)) from error
    token = create_access_token(admin, f"tg{user['id']}", role="user", minutes=WEBAPP_TOKEN_MINUTES)
    return WebAppAuthOut(access_token=token, expires_in=WEBAPP_TOKEN_MINUTES * 60, user_id=user["id"],
                         first_name=str(user.get("first_name", "")))


@app.websocket("/ws/news")
async def news_websocket(websocket: WebSocket) -> None:
    """Живе оновлення стрічки (live.py). Не в OpenAPI — описано в API_DESCRIPTION."""
    await live.serve(websocket, websocket.app.state.live, websocket.app.state.live_origins)
