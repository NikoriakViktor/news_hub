"""Таблиця `news` — модель SQLAlchemy 2.0 (`Mapped` + `mapped_column`), як `models/user.py` у стартовому шаблоні бекенду.

Дві моделі на одну новину, і це навмисно:
- `NewsItem` (Pydantic, models.py) — **перевірка** даних з парсера й тіла запиту;
- `NewsRow` (SQLAlchemy, тут) — **рядок таблиці**: id, унікальний url, час збору.

Крок 7: результат аналізу LLM — у тих самих рядках (`summary` … `analyzed_at`, міграція 0002).
Усі поля можуть бути NULL: новину зберігаємо одразу, аналізуємо пізніше (або ніколи).
Крок 8: таблиця `sources` — RSS-джерела, які додає адмін (міграція 0003).
Крок 9: таблиця `subscriptions` — ключові слова, на які чат Telegram підписався (міграція 0004);
`chat_settings` — ранковий дайджест чату: увімкнено чи ні, о котрій годині, коли надіслано востаннє (міграція 0005);
`topics` — підписка на тему своїми словами з ключовими словами-фільтром (міграція 0006);
`news.event_id` — одна подія з різних джерел: id першої новини події (міграція 0007);
`news.lead`, `news.brief` — короткий опис у стрічці: зі стрічки сайту і від моделі (міграція 0009);
`analytics_days` — підсумки «📊 Аналітики» за минулі дні: лінії трендів живуть і після чистки старих новин (міграція 0010).
"""
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, Date, DateTime, SmallInteger, String, Text, Time, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


class NewsRow(Base):
    __tablename__ = "news"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)    # унікальність гарантує база, а не код
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str] = mapped_column(String(100), index=True)
    lang: Mapped[str] = mapped_column(String(2), index=True)
    category: Mapped[str] = mapped_column(String(100), index=True)
    published_time: Mapped[time | None] = mapped_column(Time)
    scraped_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    # Аналіз LLM (крок 7): NULL — ще не аналізували
    summary: Mapped[str | None] = mapped_column(String(300))
    ai_category: Mapped[str | None] = mapped_column(String(30), index=True)
    sentiment: Mapped[str | None] = mapped_column(String(10), index=True)
    keywords: Mapped[list[str] | None] = mapped_column(JSON)
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Подія (крок 9): новини різних джерел про те саме мають однаковий event_id — id першої з них.
    # NULL — ще не розібрано (новини до міграції 0007): така новина — сама собі подія.
    event_id: Mapped[int | None] = mapped_column(index=True)
    # Світові стрічки (крок 9): оригінальний заголовок, якщо title — переклад українською
    original_title: Mapped[str | None] = mapped_column(String(300))
    # Пошук (крок 9): заголовок, оригінал, підсумок і ключові слова одним рядком у нижньому регістрі (casefold
    # у Python). SQLite у lower()/LIKE знижує регістр лише латиниці — «нбу» не знаходило «НБУ»; рядок, уже
    # знижений у Python, однаково шукається і в SQLite, і в PostgreSQL. Заповнює repository.py.
    search_text: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Опис у стрічці (крок 9). lead — зі стрічки сайту чи сторінки статті, без моделі (lead.py); brief — одне
    # речення від моделі під час збору (describe.py). NULL — ще не пробували; "" — пробували, опису немає
    # (збирач більше не повертається до цієї новини). Окремо від summary: summary — частина повного аналізу.
    lead: Mapped[str | None] = mapped_column(String(300))
    brief: Mapped[str | None] = mapped_column(String(200))

    def __repr__(self) -> str:
        return f"<NewsRow id={self.id} lang={self.lang} title={self.title[:30]!r}>"


class SourceRow(Base):
    """RSS-джерело, яке додав адмін (крок 8). Адресу перевіряє safe_fetch — і при додаванні, і при кожному збиранні."""
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    url: Mapped[str] = mapped_column(String(500), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"<SourceRow id={self.id} url={self.url!r}>"


class SubscriptionRow(Base):
    """Підписка чату Telegram на ключове слово (крок 9).

    Основа — `models/subscription.py` стартового шаблону бекенду (там підписка — тариф користувача); тут — пара
    «чат + слово». chat_id — BigInteger: id у Telegram бувають довшими за 32 біти (групи: -100…).
    """
    __tablename__ = "subscriptions"
    __table_args__ = (UniqueConstraint("chat_id", "keyword", name="uq_subscription_chat_keyword"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    keyword: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"<SubscriptionRow chat_id={self.chat_id} keyword={self.keyword!r}>"


class ChatSettingsRow(Base):
    """Налаштування чату Telegram (крок 9): ранковий дайджест. Рядка немає — усе за замовчуванням (вимкнено)."""
    __tablename__ = "chat_settings"

    chat_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    digest_enabled: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    digest_hour: Mapped[int] = mapped_column(SmallInteger, default=9)          # година за Києвом, 0–23
    last_digest_on: Mapped[date | None] = mapped_column(Date)                 # дата (Київ) останньої розсилки
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"<ChatSettingsRow chat_id={self.chat_id} digest={self.digest_enabled}@{self.digest_hour}>"


class TopicRow(Base):
    """Підписка на тему своїми словами (крок 9): «ціни на пальне й тарифи», а не одне слово.

    keywords — основи слів для швидкого фільтра (витягнуті ОДИН раз, коли тему створено): новини без жодного
    збігу модель не бачить — і не платимо за них. Збіги вже перевіряє модель (topics.py).
    """
    __tablename__ = "topics"
    __table_args__ = (UniqueConstraint("chat_id", "text", name="uq_topic_chat_text"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    chat_id: Mapped[int] = mapped_column(BigInteger, index=True)
    text: Mapped[str] = mapped_column(String(200))
    keywords: Mapped[list[str]] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"<TopicRow chat_id={self.chat_id} text={self.text[:30]!r}>"


class AnalyticsDayRow(Base):
    """Знімок цифр «📊 Аналітики» за один минулий день (за Києвом): пише збирач раз на день (analytics.py)."""
    __tablename__ = "analytics_days"

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    stats: Mapped[dict[str, Any]] = mapped_column(JSON)                         # analytics.DayStats
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def __repr__(self) -> str:
        return f"<AnalyticsDayRow {self.day}>"
