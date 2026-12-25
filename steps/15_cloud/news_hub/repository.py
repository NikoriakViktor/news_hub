"""Репозиторій новин: увесь SQL агрегатора в одному місці.

`BaseRepository` — `backend/repositories/base.py` стартового шаблону бекенду (загальний CRUD
для будь-якої моделі). `NewsRepository` має **ті самі методи, що `NewsStore` з кроку 2**
(`add_many`, `find`, `count`, `stats`, `clear`) — тому ендпоінти майже не змінились:
лише `store.find(...)` → `await repo.find(...)`.

Крок 7: аналіз LLM — `save_analysis`, `find_unanalyzed` (для пакетної задачі), фільтри й статистика
за темою (`ai_category`) і тональністю.
Крок 8: `SourceRepository` — RSS-джерела адміна.
Крок 9: `insert_new` (які саме новини нові — для сповіщень), `latest` (для /news у боті),
`SubscriptionRepository` — підписки чатів Telegram на ключові слова; `ChatSettingsRepository` — ранковий дайджест;
`find(newest=True)` — стрічка для бота (спершу найновіші); `TopicRepository` — теми своїми словами;
`find_events` / `event_members` / `recent` — одна подія з різних джерел (events.py); `search_text` і
`search_query` — пошук без регістру кирилиці, за основами й варіантами слів (search.py); фільтр `group`
(Україна / Світ / Крипто) — за доменами реєстру sites.py.
"""
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Any, Generic, TypeVar

from sqlalchemy import ColumnElement, and_, delete, false, func, or_, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import AsyncSession

from .analysis import NewsAnalysis
from .db import Base
from .models import NewsItem
from .search import Query, fold, search_text_of
from .sites import Group, domains_of
from .tables import ChatSettingsRow, NewsRow, SourceRow, SubscriptionRow, TopicRow

ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    model: type[ModelT]

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, obj_id: int) -> ModelT | None:
        return await self._session.get(self.model, obj_id)

    async def add(self, obj: ModelT) -> ModelT:
        self._session.add(obj)
        await self._session.flush()      # INSERT зараз, щоб отримати id і помилки обмежень; COMMIT — у get_db
        return obj

    async def delete(self, obj: ModelT) -> None:
        await self._session.delete(obj)
        await self._session.flush()

    async def count(self) -> int:
        return (await self._session.execute(select(func.count()).select_from(self.model))).scalar_one()


@dataclass(frozen=True)
class NewNews:
    """Щойно збережена новина — те, що потрібно для сповіщення (крок 9)."""
    id: int
    title: str
    url: str
    lang: str = "uk"
    source: str = ""
    event_id: int | None = None          # заповнює events.py після збору: та сама подія — той самий id
    lead: str | None = None              # опис зі стрічки (lead.py)
    brief: str | None = None             # одне речення від моделі (describe.py)


def news_values(item: NewsItem) -> dict[str, Any]:
    """Перевірений NewsItem → значення стовпців таблиці."""
    return {"url": str(item.url), "title": item.title, "source": item.source, "lang": item.lang,
            "category": item.category, "published_time": item.published_time,
            "original_title": item.original_title, "lead": item.lead, "brief": item.brief,
            "search_text": search_text_of(item.title, item.original_title, lead=item.lead, brief=item.brief)}


def refresh_search_text(row: NewsRow) -> None:
    """Перерахувати news.search_text після зміни заголовка, аналізу чи опису."""
    row.search_text = search_text_of(row.title, row.original_title, row.summary, row.keywords,
                                     row.lead or None, row.brief or None)


def in_group(group: Group) -> ColumnElement[bool]:
    """Новини сайтів групи (sites.py): домен або його піддомен (auto.rbc.ua — теж rbc.ua)."""
    return or_(*[or_(NewsRow.source == domain, NewsRow.source.endswith("." + domain, autoescape=True))
                 for domain in domains_of(group)])


def matches(query: Query) -> ColumnElement[bool]:
    """WHERE для розгорнутого запиту: (варіант1 OR варіант2 …) AND (…) — OR будь-яка фраза моделі.

    search_text уже знижений у Python, варіанти — теж; тож LIKE без lower() — однаково в SQLite і PostgreSQL.
    """
    def has(text: str) -> ColumnElement[bool]:
        return NewsRow.search_text.contains(text, autoescape=True)
    words = [or_(*[has(v) for v in group]) for group in query.groups if group]
    options = ([and_(*words)] if words else []) + [has(phrase) for phrase in query.phrases]
    return or_(*options) if options else false()


EVENT_KEY = func.coalesce(NewsRow.event_id, NewsRow.id)       # подія новини: event_id або вона сама


class NewsRepository(BaseRepository[NewsRow]):
    model = NewsRow

    async def add_many(self, items: Iterable[NewsItem]) -> int:
        """INSERT … ON CONFLICT (url) DO NOTHING: дублікати відсіює база; повертає, скільки додано."""
        return len(await self.insert_new(items))

    async def insert_new(self, items: Iterable[NewsItem]) -> list[NewNews]:
        """Те саме, але повертає саме нові новини (RETURNING лише вставлених рядків) — для сповіщень."""
        rows = [news_values(item) for item in items]
        if not rows:
            return []
        dialect = self._session.get_bind().dialect.name
        stmt = (postgresql.insert(NewsRow) if dialect == "postgresql" else sqlite.insert(NewsRow)) \
            .values(rows).on_conflict_do_nothing(index_elements=["url"]) \
            .returning(NewsRow.id, NewsRow.title, NewsRow.url, NewsRow.lang, NewsRow.source, NewsRow.lead,
                       NewsRow.brief)
        return [NewNews(id=row.id, title=row.title, url=row.url, lang=row.lang, source=row.source, lead=row.lead,
                        brief=row.brief)
                for row in await self._session.execute(stmt)]

    # --- опис у стрічці (крок 9): дозаповнення новин, збережених раніше ------------------------------

    async def fill_leads(self, leads: Mapping[str, str]) -> int:
        """{url: лід} → у новини, де ліду ще немає (NULL). Стрічка показує той самий url знову — заповнюємо."""
        if not leads:
            return 0
        rows = (await self._session.scalars(
            select(NewsRow).where(NewsRow.url.in_(list(leads)), NewsRow.lead.is_(None)))).all()
        for row in rows:
            row.lead = leads[row.url]
            refresh_search_text(row)
        await self._session.flush()
        return len(rows)

    async def save_leads(self, rows: Iterable[NewsRow], leads: Mapping[str, str]) -> None:
        """Ліди зі сторінок статей → у рядки; немає в словнику — "" (шукали, опису немає)."""
        for row in rows:
            row.lead = leads.get(row.url, "")
            refresh_search_text(row)
        await self._session.flush()

    async def without_lead(self, domain: str, limit: int) -> list[NewsRow]:
        """Найновіші новини сайту, для яких лід ще не шукали (lead IS NULL)."""
        stmt = (select(NewsRow).where(NewsRow.lead.is_(None),
                                      or_(NewsRow.source == domain, NewsRow.source.endswith("." + domain)))
                .order_by(NewsRow.id.desc()).limit(limit))
        return list((await self._session.scalars(stmt)).all())

    async def without_brief(self, limit: int) -> list[NewsRow]:
        """Найновіші новини, яким модель ще не писала опис: українські з лідом або англійські (ще й переклад)."""
        stmt = (select(NewsRow).where(NewsRow.brief.is_(None), or_(
            and_(NewsRow.lang == "uk", NewsRow.lead.is_not(None), NewsRow.lead != ""), NewsRow.lang == "en"))
            .order_by(NewsRow.id.desc()).limit(limit))
        return list((await self._session.scalars(stmt)).all())

    async def existing_urls(self, urls: Iterable[str]) -> set[str]:
        """Які з адрес уже є в базі (крок 9: перекладати лише нові заголовки)."""
        urls = list(urls)
        if not urls:
            return set()
        return set((await self._session.scalars(select(NewsRow.url).where(NewsRow.url.in_(urls)))).all())

    async def latest(self, limit: int = 5, lang: str = "") -> list[NewsRow]:
        """Найновіші за часом збору (id зростає разом із ним); lang — лише цією мовою."""
        stmt = select(NewsRow).order_by(NewsRow.id.desc()).limit(limit)
        if lang:
            stmt = stmt.where(NewsRow.lang == lang)
        return list((await self._session.scalars(stmt)).all())

    async def create(self, item: NewsItem) -> NewsRow:
        """Одна новина; такий самий url уже є → IntegrityError (ловить ендпоінт → 409)."""
        return await self.add(NewsRow(**news_values(item)))

    async def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
                   lang: str = "", ai_category: str = "", sentiment: str = "", newest: bool = False) -> list[NewsRow]:
        order = NewsRow.id.desc() if newest else NewsRow.id         # крок 9: стрічка бота — спершу найновіші
        stmt = select(NewsRow).order_by(order).offset(skip).limit(limit)
        if ai_category:
            stmt = stmt.where(NewsRow.ai_category == ai_category)
        if sentiment:
            stmt = stmt.where(NewsRow.sentiment == sentiment)
        if category:
            stmt = stmt.where(NewsRow.category == category)
        if source:
            stmt = stmt.where(NewsRow.source == source)
        if lang:
            stmt = stmt.where(NewsRow.lang == lang)
        return list((await self._session.scalars(stmt)).all())

    async def page_after(self, last_id: int, limit: int) -> list[NewsRow]:
        """Крок 13 (експорт): наступні `limit` новин після last_id. Не OFFSET: базі не треба щоразу
        відраховувати вже віддані рядки, а новина, видалена посеред експорту, не зсуває решту."""
        stmt = select(NewsRow).where(NewsRow.id > last_id).order_by(NewsRow.id).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def search(self, q: str | Query, limit: int = 20, newest: bool = False) -> list[NewsRow]:
        """Новини за запитом без урахування регістру будь-якої абетки (search_text, крок 9).

        Рядок q — як і раніше, підрядок (лише знижений); `Query` — основи й варіанти слів (search.expand).
        Значення — параметри запиту, а не частина SQL; autoescape: % і _ — звичайні символи.
        """
        order = NewsRow.id.desc() if newest else NewsRow.id
        where = matches(q) if isinstance(q, Query) else NewsRow.search_text.contains(fold(q), autoescape=True)
        stmt = select(NewsRow).where(where).order_by(order).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def search_any(self, words: Iterable[str], limit: int = 8) -> list[NewsRow]:
        """Крок 9 (питання до новин): новини, де є хоч одне зі слів; спершу найновіші."""
        conditions = [NewsRow.search_text.contains(fold(word), autoescape=True) for word in words if word]
        if not conditions:
            return []
        stmt = select(NewsRow).where(or_(*conditions)).order_by(NewsRow.id.desc()).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def stats(self) -> dict[str, dict[str, int]]:
        """SELECT <поле>, count(*) … GROUP BY <поле> — для категорій, мов і джерел."""
        result: dict[str, dict[str, int]] = {}
        for field in ("category", "lang", "source", "ai_category", "sentiment"):
            column = getattr(NewsRow, field)
            rows = await self._session.execute(       # NULL (ще не аналізовані) — не рахуємо
                select(column, func.count()).where(column.is_not(None)).group_by(column)
                .order_by(func.count().desc(), column))
            result[field] = {value: count for value, count in rows}
        return result

    async def find_unanalyzed(self, limit: int) -> list[NewsRow]:
        stmt = select(NewsRow).where(NewsRow.analyzed_at.is_(None)).order_by(NewsRow.id).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def save_analysis(self, row: NewsRow, analysis: NewsAnalysis) -> datetime:
        """Записує аналіз у рядок новини; повертає час аналізу."""
        row.summary, row.ai_category, row.sentiment = analysis.summary, analysis.category, analysis.sentiment
        row.keywords = list(analysis.keywords)
        refresh_search_text(row)                                                           # і за ними
        row.analyzed_at = analyzed_at = datetime.now(timezone.utc)
        await self._session.flush()
        return analyzed_at

    async def clear(self) -> int:
        return len((await self._session.execute(delete(NewsRow).returning(NewsRow.id))).all())

    # --- події (крок 9): event_id — id першої новини події; NULL — новина сама собі подія -------------

    async def recent(self, since: timedelta, lang: str, before_id: int, limit: int = 300) -> list[NewsRow]:
        """Кандидати в «ту саму подію»: ця мова, зібрані за останні `since`, старші за before_id."""
        border = datetime.now(timezone.utc) - since
        stmt = (select(NewsRow).where(NewsRow.lang == lang, NewsRow.id < before_id, NewsRow.scraped_at >= border)
                .order_by(NewsRow.id.desc()).limit(limit).execution_options(populate_existing=True))
        return list((await self._session.scalars(stmt)).all())

    async def set_event(self, news_id: int, event_id: int) -> None:
        await self._session.execute(update(NewsRow).where(NewsRow.id == news_id).values(event_id=event_id))

    async def find_events(self, *, skip: int = 0, limit: int = 10, lang: str = "", ai_category: str = "",
                          group: Group | None = None) -> list[NewsRow]:
        """Стрічка подій: з кожної події — найновіша новина (серед тих, що пройшли фільтри); спершу найновіші."""
        leads = select(func.max(NewsRow.id)).group_by(EVENT_KEY)
        if lang:
            leads = leads.where(NewsRow.lang == lang)
        if group:
            leads = leads.where(in_group(group))
        if ai_category:
            leads = leads.where(NewsRow.ai_category == ai_category)
        stmt = select(NewsRow).where(NewsRow.id.in_(leads)).order_by(NewsRow.id.desc()).offset(skip).limit(limit)
        return list((await self._session.scalars(stmt)).all())

    async def event_keys_since(self, since: timedelta, limit: int = 1000) -> list[int]:
        """Події, у яких за останні `since` з'явилася хоч одна новина — від найсвіжішої (для «Головне зараз»)."""
        border = datetime.now(timezone.utc) - since
        stmt = (select(EVENT_KEY).where(NewsRow.scraped_at >= border).order_by(NewsRow.id.desc()).limit(limit))
        return list(dict.fromkeys((await self._session.scalars(stmt)).all()))

    async def event_members(self, keys: Iterable[int]) -> dict[int, list[NewsRow]]:
        """Подія → усі її новини (за id, від першої). Ключ — event_id або id новини без події."""
        keys = list(keys)
        members: dict[int, list[NewsRow]] = {key: [] for key in keys}
        if keys:
            stmt = select(NewsRow).where(EVENT_KEY.in_(keys)).order_by(NewsRow.id)
            for row in await self._session.scalars(stmt):
                members[row.event_id or row.id].append(row)
        return members



class SourceRepository(BaseRepository[SourceRow]):
    model = SourceRow

    async def create(self, url: str, name: str) -> SourceRow:
        """Такий самий url уже є → IntegrityError (ловить ендпоінт → 409)."""
        return await self.add(SourceRow(url=url, name=name))

    async def all(self) -> list[SourceRow]:
        return list((await self._session.scalars(select(SourceRow).order_by(SourceRow.id))).all())


class SubscriptionRepository(BaseRepository[SubscriptionRow]):
    """Підписки: (chat_id, keyword) унікальні — повторна підписка нічого не додає."""
    model = SubscriptionRow

    async def subscribe(self, chat_id: int, keyword: str) -> bool:
        """True — нова підписка; False — уже була."""
        dialect = self._session.get_bind().dialect.name
        insert = postgresql.insert if dialect == "postgresql" else sqlite.insert
        stmt = insert(SubscriptionRow).values(chat_id=chat_id, keyword=keyword) \
            .on_conflict_do_nothing(index_elements=["chat_id", "keyword"]).returning(SubscriptionRow.id)
        return (await self._session.execute(stmt)).first() is not None

    async def list_for_chat(self, chat_id: int) -> list[SubscriptionRow]:
        """Підписки чату з id — для кнопок «❌ слово» (у callback_data — id, а не слово: ліміт 64 байти)."""
        stmt = select(SubscriptionRow).where(SubscriptionRow.chat_id == chat_id).order_by(SubscriptionRow.keyword)
        return list((await self._session.scalars(stmt)).all())

    async def unsubscribe_id(self, chat_id: int, subscription_id: int) -> str | None:
        """Видалити підписку за id — лише свого чату; повертає слово або None, якщо такої немає."""
        stmt = delete(SubscriptionRow).where(SubscriptionRow.chat_id == chat_id, SubscriptionRow.id == subscription_id) \
            .returning(SubscriptionRow.keyword)
        keyword: str | None = (await self._session.execute(stmt)).scalar_one_or_none()
        return keyword

    async def unsubscribe(self, chat_id: int, keyword: str) -> bool:
        stmt = delete(SubscriptionRow).where(SubscriptionRow.chat_id == chat_id, SubscriptionRow.keyword == keyword) \
            .returning(SubscriptionRow.id)
        return (await self._session.execute(stmt)).first() is not None

    async def for_chat(self, chat_id: int) -> list[str]:
        stmt = select(SubscriptionRow.keyword).where(SubscriptionRow.chat_id == chat_id).order_by(SubscriptionRow.keyword)
        return list((await self._session.scalars(stmt)).all())

    async def by_chat(self) -> dict[int, list[str]]:
        """Усі підписки: чат → ключові слова (для розсилки після збору)."""
        result: dict[int, list[str]] = {}
        stmt = select(SubscriptionRow.chat_id, SubscriptionRow.keyword).order_by(SubscriptionRow.chat_id,
                                                                                   SubscriptionRow.keyword)
        for chat_id, keyword in await self._session.execute(stmt):
            result.setdefault(chat_id, []).append(keyword)
        return result

    async def remove_chat(self, chat_id: int) -> int:
        """Чат заблокував бота — його підписки більше не потрібні."""
        stmt = delete(SubscriptionRow).where(SubscriptionRow.chat_id == chat_id).returning(SubscriptionRow.id)
        return len((await self._session.execute(stmt)).all())


class ChatSettingsRepository(BaseRepository[ChatSettingsRow]):
    """Ранковий дайджест чату (крок 9). Рядка немає — дайджест вимкнено, година за замовчуванням."""
    model = ChatSettingsRow

    async def save(self, chat_id: int, digest_enabled: bool, digest_hour: int) -> ChatSettingsRow:
        row = await self._session.get(ChatSettingsRow, chat_id)
        if row is None:
            row = ChatSettingsRow(chat_id=chat_id)
            self._session.add(row)
        row.digest_enabled, row.digest_hour = digest_enabled, digest_hour
        row.updated_at = datetime.now(timezone.utc)
        await self._session.flush()
        return row

    async def claim_due(self, hour: int, today: date) -> list[int]:
        """Чати, яким саме зараз пора дайджест, — і позначити «сьогодні надіслано» одним UPDATE.

        UPDATE … WHERE last_digest_on IS NULL OR last_digest_on < :today RETURNING chat_id: якщо дайджест
        розсилають два процеси, кожен чат дістанеться лише одному — повторно ніхто не отримає.
        """
        stmt = update(ChatSettingsRow).where(
            ChatSettingsRow.digest_enabled.is_(True), ChatSettingsRow.digest_hour == hour,
            or_(ChatSettingsRow.last_digest_on.is_(None), ChatSettingsRow.last_digest_on < today),
        ).values(last_digest_on=today).returning(ChatSettingsRow.chat_id)
        return list((await self._session.scalars(stmt)).all())

    async def disable(self, chat_id: int) -> None:
        """Чат заблокував бота — дайджест йому більше не шлемо."""
        await self._session.execute(update(ChatSettingsRow).where(ChatSettingsRow.chat_id == chat_id)
                                    .values(digest_enabled=False))


class TopicRepository(BaseRepository[TopicRow]):
    """Теми своїми словами (крок 9). Не більше MAX_TOPICS на чат — перевіряє ендпоінт."""
    model = TopicRow

    async def list_for_chat(self, chat_id: int) -> list[TopicRow]:
        stmt = select(TopicRow).where(TopicRow.chat_id == chat_id).order_by(TopicRow.id)
        return list((await self._session.scalars(stmt)).all())

    async def find(self, chat_id: int, text: str) -> TopicRow | None:
        stmt = select(TopicRow).where(TopicRow.chat_id == chat_id, TopicRow.text == text)
        return (await self._session.scalars(stmt)).first()

    async def create(self, chat_id: int, text: str, keywords: list[str]) -> TopicRow:
        return await self.add(TopicRow(chat_id=chat_id, text=text, keywords=keywords))

    async def remove(self, chat_id: int, topic_id: int) -> str | None:
        """Тема цього чату за id → її текст; чужа чи неіснуюча — None."""
        stmt = delete(TopicRow).where(TopicRow.chat_id == chat_id, TopicRow.id == topic_id).returning(TopicRow.text)
        return (await self._session.execute(stmt)).scalar_one_or_none()

    async def all(self) -> list[TopicRow]:
        return list((await self._session.scalars(select(TopicRow).order_by(TopicRow.chat_id, TopicRow.id))).all())

    async def remove_chat(self, chat_id: int) -> int:
        stmt = delete(TopicRow).where(TopicRow.chat_id == chat_id).returning(TopicRow.id)
        return len((await self._session.execute(stmt)).all())
