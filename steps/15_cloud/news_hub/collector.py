"""Свіжі новини самі (крок 9): збирач за розкладом і цикл розкладу в процесі API.

Раніше новини з'являлися, лише коли адмін натискав «зібрати» (`POST /api/scrape`, `/scrape` у боті) або зовнішній
планувальник надсилав підписаний webhook (крок 8). Бот без цього показував учорашнє, а підписки мовчали.

`SCRAPE_INTERVAL_MINUTES` (порожньо або 0 — вимкнено; менше 5 — помилка при старті): раз на інтервал API
- збирає українські сторінки rbc.ua (той самий `scrape_all_async`, що й `POST /api/scrape`);
- і RSS-джерела з таблиці `sources` (через `safe_fetch`, як `POST /api/sources/{id}/fetch`); якщо джерел немає —
  стрічку «Української правди» `DEFAULT_RSS` (у таблицю її не записуємо: щойно адмін додасть своє джерело,
  збирач бере лише джерела адміна);
- перевіряє `NewsItem`, зберігає нові, скидає кеш, сповіщає підписників (`Notifier`);
- зі справжньою моделлю аналізує до `COLLECT_ANALYZE` нових українських новин — для дайджесту.

- світові й крипто-стрічки з реєстру sites.py (`FOREIGN_FEEDS=on|off`, типово on): найновіші
  `FOREIGN_PER_FEED` з кожної; без моделі заголовки лишаються англійською (🇬🇧 у боті);
- опис у стрічці: лід — з опису RSS (lead.py), а новинам rbc.ua (у стрічці сайту опису немає) — зі сторінки
  статті, до `LEAD_FETCH` сторінок за збір; зі справжньою моделлю — ще й опис одним реченням (describe.py) і, для
  англійських, переклад заголовка тим самим викликом (оригінал — у `original_title`);
- дозаповнює новини, збережені раніше: лід — коли стрічка знову показує ту саму новину (і сторінки rbc.ua в межах
  тієї ж стелі), опис від моделі — у вільні місця останнього пакета (`BACKFILL`), тож база заповнюється поступово
  без окремих викликів. Ціна збору в моделі: 1 виклик на кожні 15 нових новин з лідом чи англійських (не більше
  3), плюс до `COLLECT_ANALYZE` аналізів;
- аналіз головних подій доби (assist.analyze_event: суть, чому важливо, порівняння джерел) — до `INSIGHT_TOP`
  подій з 2+ джерел, лише тих, чиєї версії (набору сайтів) ще немає в кеші; Mini App і бот показують його одразу;
- раз на день — знімки минулих днів для трендів «📊 Аналітики» (analytics.save_snapshots, без моделі).
  Разом за збір — не більше 3 + `COLLECT_ANALYZE` + `INSIGHT_TOP` викликів моделі;
Де працює: лише в lifespan API (і для webhook, і для polling): там база, LLM і `Notifier`. Бот — клієнт API.
Скільки б процесів API не було, слот у Redis (`SET collector:slot NX EX інтервал`) пускає один збір на інтервал;
слот не звільняється після збору — він сам «згорає», коли мине інтервал. Кожен збір ще й рахується в тому самому
`LIMITS["scrape"]`, що й `POST /api/scrape*`.
"""
import asyncio
import logging
import os
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from . import analytics, assist, events
from .analysis import AnalysisCache, InvalidLLMOutput, analyze_news
from .cache import NewsCache
from .describe import BATCH, DESCRIBE_LIMIT, Described, ToDescribe, describe_news
from .lead import LEAD_FETCH, fetch_leads
from .llm import CircuitBreaker, GuardedLLM, LLMClient, LLMError, is_real_llm
from .middleware import LIMITS, RateLimiter
from .models import NewsItem, is_rbc_host, validate_news
from .parser import RawNews
from .repository import NewNews, NewsRepository, SourceRepository, refresh_search_text
from .rss import parse_feed, parse_pravda_rss
from .safe_fetch import DEFAULT_POLICY, FetchError, FetchPolicy, UnsafeURL, safe_fetch
from .scraper import PAGES, ScrapeOutcome, scrape_all_async
from .sites import FOREIGN_FEEDS
from .tables import NewsRow

logger = logging.getLogger("news_hub")

MIN_INTERVAL = 5                                             # хвилин: частіше не смикаємо чужі сайти
# Бот показує новини українською. На rbc.ua українські тексти — за адресами /rus/… і на головній (її посилання
# ведуть на /rus/), а за /ukr/… — російські (перевірено живим збором 10.12.2026: головна 115 uk з 116,
# /rus/news/ 26 з 26, /ukr/news/ — 21 ru і 5 без «своїх» літер). Тож беремо все, крім /ukr/.
COLLECT_PAGES = [page for page in PAGES if "/ukr/" not in page]
DEFAULT_RSS = ("https://www.pravda.com.ua/rss/view_news/",)
FOREIGN_PER_FEED = 5                                         # найновіших зі світової стрічки за збір
COLLECT_ANALYZE = 5                                          # нових аналізів LLM за один збір — не більше
INSIGHT_TOP = 5                                              # аналізів головних подій за збір — не більше
BACKFILL = BATCH                                             # старих новин без опису — до одного пакета за збір
SLOT_KEY = "collector:slot"
TICK = 60                                                    # секунд між кроками циклу розкладу

Scrape = Callable[[list[str] | None], Awaitable[ScrapeOutcome]]
FetchText = Callable[[str], Awaitable[str]]


def load_collect_interval(env: Mapping[str, str] = os.environ) -> int | None:
    """SCRAPE_INTERVAL_MINUTES → хвилини або None (вимкнено). Не число чи менше 5 — помилка при старті."""
    raw = env.get("SCRAPE_INTERVAL_MINUTES", "").strip()
    if raw in ("", "0"):
        return None
    if not (raw.isascii() and raw.isdecimal()):
        raise RuntimeError("SCRAPE_INTERVAL_MINUTES — ціле число хвилин (0 або порожньо — вимкнено)")
    if int(raw) < MIN_INTERVAL:
        raise RuntimeError(f"SCRAPE_INTERVAL_MINUTES: не частіше, ніж раз на {MIN_INTERVAL} хв")
    return int(raw)


def load_foreign_feeds(env: Mapping[str, str] = os.environ) -> bool:
    """FOREIGN_FEEDS=on|off (типово on): чи читати світові й крипто-стрічки реєстру sites.py."""
    raw = env.get("FOREIGN_FEEDS", "on").strip().casefold() or "on"
    if raw not in ("on", "off"):
        raise RuntimeError("FOREIGN_FEEDS — on або off")
    return raw == "on"


def rss_fetcher(policy: FetchPolicy = DEFAULT_POLICY) -> FetchText:
    async def fetch(url: str) -> str:
        return (await safe_fetch(url, policy)).text()
    return fetch


@dataclass
class CollectReport:
    found: int = 0
    saved: int = 0
    rejected: int = 0
    analyzed: int = 0
    notified: int = 0
    described: int = 0                                       # новин з описом від моделі (нових і старих)
    leads: int = 0                                           # старим новинам дописано лід
    insights: int = 0                                        # нових аналізів головних подій (виклики моделі)
    snapshots: int = 0                                       # знімків днів для «📊 Аналітики»
    errors: list[str] = field(default_factory=list)


@dataclass
class Collector:
    session_factory: async_sessionmaker[AsyncSession]
    redis: Redis
    interval_minutes: int
    scrape: Scrape = scrape_all_async
    fetch_text: FetchText = field(default_factory=rss_fetcher)
    notify: Callable[[Sequence[NewNews]], Awaitable[object]] | None = None
    llm: LLMClient | None = None
    foreign: bool = False                                    # світові стрічки (sites.py); у lifespan — з env
    fetch_article: FetchText | None = None                   # сторінка статті rbc.ua для ліду; None — не ходимо

    async def __call__(self) -> CollectReport | None:
        """Один збір, якщо слот вільний; None — цей інтервал уже зібрав хтось інший (або вичерпано ліміт)."""
        if not await self.redis.set(SLOT_KEY, "1", nx=True, ex=self.interval_minutes * 60):
            return None
        limit, window = LIMITS["scrape"]
        allowed, _, ttl = await RateLimiter(self.redis, limit=limit, window=window).hit("collector", "scrape")
        if not allowed:
            logger.warning("збирач: ліміт збору вичерпано, наступна спроба через %s с", ttl)
            return None
        report = CollectReport()
        raw: list[RawNews] = []
        outcome = await self.scrape(COLLECT_PAGES)
        raw += outcome.news
        report.errors += [f"{page.url}: {page.error}" for page in outcome.pages if page.error]
        async with self.session_factory() as session:
            urls = [source.url for source in await SourceRepository(session).all()] or list(DEFAULT_RSS)
        for url in urls:
            try:
                raw += parse_pravda_rss(await self.fetch_text(url))
            except (FetchError, UnsafeURL, ValueError) as error:     # одне джерело впало — решта збирається
                report.errors.append(f"{url}: {error}")
        for url in FOREIGN_FEEDS if self.foreign else ():
            try:
                raw += parse_feed(await self.fetch_text(url))[:FOREIGN_PER_FEED]
            except (FetchError, UnsafeURL, ValueError) as error:
                report.errors.append(f"{url}: {error}")
        valid, rejected = validate_news(raw)
        report.found, report.rejected = len(raw), len(rejected)
        async with self.session_factory() as session:
            repo = NewsRepository(session)
            known = await repo.existing_urls([str(item.url) for item in valid])
            report.leads = await repo.fill_leads({str(item.url): item.lead for item in valid
                                                  if str(item.url) in known and item.lead})
            fresh = [item for item in valid if str(item.url) not in known]
            old_rows: list[NewsRow] = []
            if self.fetch_article is not None:
                fresh, old_rows = await self._article_leads(repo, fresh)
            backfill: list[NewsRow] = []
            if is_real_llm(self.llm):
                fresh, backfill = await self._describe(repo, fresh)
            new = await repo.insert_new(fresh)
            report.leads += len(old_rows)
            report.described = sum(bool(item.brief) for item in fresh) + sum(bool(row.brief) for row in backfill)
            await session.commit()
            report.saved = len(new)
            if new and is_real_llm(self.llm):
                report.analyzed = await self._analyze(repo, session, new)
        if new:
            await NewsCache(self.redis).invalidate()                # після COMMIT
        if self.notify is not None and new:
            result = await self.notify(new)                          # тут же — розбір по подіях
            report.notified = getattr(result, "chats", 0)
        if is_real_llm(self.llm):
            report.insights = await self._insights()
        report.snapshots = await self._snapshots()
        logger.info("збирач: знайдено %s, нових %s, відхилено %s, проаналізовано %s, помилок %s",
                    report.found, report.saved, report.rejected, report.analyzed, len(report.errors))
        return report

    async def _article_leads(self, repo: NewsRepository,
                             fresh: list[NewsItem]) -> tuple[list[NewsItem], list[NewsRow]]:
        """Лід зі сторінки статті rbc.ua: спершу нові новини, у решту стелі `LEAD_FETCH` — збережені раніше.

        "" — сторінку відкривали, опису немає (чи вона не відкрилась): до цієї новини більше не повертаємось.
        """
        assert self.fetch_article is not None
        need = [str(item.url) for item in fresh if item.lead is None and is_rbc_host(item.url.host)][:LEAD_FETCH]
        old_rows = await repo.without_lead("rbc.ua", LEAD_FETCH - len(need)) if len(need) < LEAD_FETCH else []
        leads = await fetch_leads([*need, *(row.url for row in old_rows)], self.fetch_article)
        await repo.save_leads(old_rows, leads)
        fresh = [item.model_copy(update={"lead": leads[str(item.url)]}) if str(item.url) in leads else item
                 for item in fresh]
        return fresh, old_rows

    async def _describe(self, repo: NewsRepository,
                        fresh: list[NewsItem]) -> tuple[list[NewsItem], list[NewsRow]]:
        """Опис одним реченням (і переклад англійських заголовків) — новим новинам і кільком старим.

        Старі (`BACKFILL`) займають вільні місця останнього пакета: збір із 4 новими новинами — один виклик
        моделі на 4 нові й 11 старих, а не два. Без нових — один пакет старих.
        """
        assert self.llm is not None
        wanted = [item for item in fresh if item.lang == "en" or (item.lang == "uk" and item.lead)][:DESCRIBE_LIMIT]
        free = (-len(wanted)) % BATCH if wanted else BACKFILL
        backfill = await repo.without_brief(min(free, BACKFILL, DESCRIBE_LIMIT - len(wanted))) if free else []
        asks = [ToDescribe(str(item.url), item.title, item.lead or None, item.lang) for item in wanted]
        asks += [ToDescribe(row.url, row.title, row.lead or None, row.lang) for row in backfill]
        llm = GuardedLLM(self.llm, CircuitBreaker(self.redis))
        done = await describe_news(asks, llm, self.redis)
        for row in backfill:
            if row.url in done:
                self._apply_row(row, done[row.url])
        return [self._apply_item(item, done[str(item.url)]) if str(item.url) in done else item
                for item in fresh], [row for row in backfill if row.url in done]

    @staticmethod
    def _apply_item(item: NewsItem, described: Described) -> NewsItem:
        update: dict[str, object] = {"brief": described.brief or ""}       # "" — модель відповіла, опису немає
        if described.title:
            update |= {"title": described.title, "original_title": item.title, "lang": "uk"}
        return item.model_copy(update=update)

    @staticmethod
    def _apply_row(row: NewsRow, described: Described) -> None:
        row.brief = described.brief or ""
        if described.title and row.lang == "en":
            row.original_title, row.title, row.lang = row.title, described.title, "uk"
        refresh_search_text(row)

    async def _insights(self) -> int:
        """Аналіз головних подій доби заздалегідь — щоб головний екран Mini App відкривався з «чому важливо».

        Лише події з 2+ джерел, перші INSIGHT_TOP за вагою, і лише ті, чиєї версії ще немає в кеші: ще одна замітка
        того самого сайту версію не змінює (assist.event_input). Тобто не більше INSIGHT_TOP викликів за збір."""
        assert self.llm is not None
        now = datetime.now(timezone.utc)
        async with self.session_factory() as session:
            repo = NewsRepository(session)
            ranked = events.rank(await repo.event_members(await repo.event_keys_since(timedelta(hours=24))), now)
        llm, made = GuardedLLM(self.llm, CircuitBreaker(self.redis)), 0
        for event in [event for event in ranked if len(event.sources) >= 2][:INSIGHT_TOP]:
            rows = assist.event_input(event.rows)
            if await assist.cached_event(self.redis, rows) is not None:
                continue
            try:
                await assist.analyze_event(rows, llm, self.redis)
            except (LLMError, InvalidLLMOutput) as error:           # не вийшло — порахується на вимогу
                logger.warning("збирач: аналіз події %s не вдався: %s", event.key, error)
                break
            made += 1
        return made

    async def _snapshots(self) -> int:
        """Раз на день (слот у Redis) — знімки минулих днів для трендів «📊 Аналітики» (analytics_days)."""
        day = datetime.now(timezone.utc).astimezone(analytics.KYIV).date().isoformat()
        if not await self.redis.set(f"analytics:snapshot:{day}", "1", nx=True, ex=26 * 3600):
            return 0
        async with self.session_factory() as session:
            saved = await analytics.save_snapshots(session)
            await session.commit()
        return saved

    async def _analyze(self, repo: NewsRepository, session: AsyncSession, new: Sequence[NewNews]) -> int:
        assert self.llm is not None
        llm, cache, analyzed = GuardedLLM(self.llm, CircuitBreaker(self.redis)), AnalysisCache(self.redis), 0
        for item in new:
            row = await repo.get(item.id)
            if row is None or row.lang != "uk":
                continue
            try:
                result = await analyze_news(row.title, llm, cache)
            except LLMError as error:                               # квота, збій — дайджест почекає
                logger.warning("збирач: аналіз зупинено: %s", error)
                break
            await repo.save_analysis(row, result.analysis)
            await session.commit()
            analyzed += 1
            if analyzed >= COLLECT_ANALYZE:
                break
        return analyzed


Task = Callable[[], Awaitable[object]]


async def run_due(tasks: Sequence[Task]) -> dict[str, bool]:
    """Один оберт розкладу: назва задачі → чи обійшлося без помилки. Крок 15: його ж викликає `POST /api/webhooks/tick`."""
    done: dict[str, bool] = {}
    for task in tasks:
        name = type(task).__name__
        try:
            await task()
            done[name] = True
        except Exception:
            logger.exception("розклад: задача %s впала", name)
            done[name] = False
    return done


async def run_schedule(tasks: Sequence[Task], tick: float = TICK) -> None:
    """Цикл розкладу в lifespan API: кожні `tick` секунд — кожна задача (збирач, ранковий дайджест).

    Задача сама вирішує, чи пора (слот у Redis, година в базі). Помилка однієї задачі не зупиняє цикл.
    Зупиняється скасуванням (`task.cancel()` при зупинці API).

    Перший запуск — через `tick` після старту, а не одразу: спершу API стартує повністю, а короткий запуск
    (тест із lifespan, перевірка контейнера) не встигає торкнутися бази з фонової задачі.
    """
    while True:
        await asyncio.sleep(tick)
        await run_due(tasks)
