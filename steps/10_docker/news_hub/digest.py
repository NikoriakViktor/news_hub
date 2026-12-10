"""Дайджест «головне за темами» — один для `GET /api/digest`, бота й ранкової розсилки. Крок 9.

Дайджест лише читає базу: тему й тональність новина отримує раніше (аналіз картки, збирач за розкладом,
`POST /api/analyze/jobs`). Без справжньої моделі (немає ключа або `LLM_PROVIDER=fake`) теми не показуємо зовсім —
лише свіжі заголовки й чесну примітку, як увімкнути аналіз. Раніше бот з FakeLLM показував «Інше: <заголовок>»
на кожному рядку: FakeLLM повторює заголовок, і це виглядало як аналіз, хоча ним не було.
"""
from pydantic import BaseModel, Field

from .repository import NewsRepository

DIGEST_LANG = "uk"
OTHER = "Інше"


class DigestItem(BaseModel):
    id: int = Field(description="id новини")
    title: str = Field(description="заголовок")
    url: str = Field(description="посилання на новину")
    source: str = Field(description="домен джерела")
    summary: str | None = Field(default=None, description="підсумок LLM; null — не аналізували")
    sentiment: str | None = Field(default=None, description="тональність LLM; null — не аналізували")
    lead: str | None = Field(default=None, description="опис зі стрічки сайту; null — немає")
    brief: str | None = Field(default=None, description="опис одним реченням від моделі; null — немає")


class DigestGroup(BaseModel):
    topic: str = Field(description="тема за аналізом LLM")
    items: list[DigestItem]


class Digest(BaseModel):
    analysis: bool = Field(description="чи є справжня модель; false — теми й тональність не показуються")
    note: str | None = Field(default=None, description="чому аналізу немає і як його увімкнути")
    total: int = Field(description="скільки останніх новин розглянуто")
    analyzed: int = Field(description="скільки з них уже проаналізовано")
    groups: list[DigestGroup] = Field(description="проаналізовані новини за темами; більші теми — вище, «Інше» — останнє")
    headlines: list[DigestItem] = Field(description="ще не проаналізовані (або всі, коли аналізу немає)")
    pending: list[int] = Field(description="id новин без аналізу — їх варто проаналізувати")


async def build_digest(repo: NewsRepository, analysis: bool, note: str | None, limit: int = 10) -> Digest:
    """Останні `limit` подій (не новин): та сама подія з кількох сайтів — один рядок (events.py)."""
    rows = await repo.find_events(limit=limit, lang=DIGEST_LANG)
    items = {row.id: DigestItem(id=row.id, title=row.title, url=row.url, source=row.source,
                                summary=row.summary, sentiment=row.sentiment, lead=row.lead or None,
                                brief=row.brief or None) for row in rows}
    analyzed = [row for row in rows if row.analyzed_at is not None and row.ai_category]
    groups: dict[str, list[DigestItem]] = {}
    if analysis:
        for row in analyzed:
            groups.setdefault(row.ai_category or OTHER, []).append(items[row.id])
    done = {item.id for group in groups.values() for item in group}
    ordered = sorted(groups.items(), key=lambda pair: (pair[0] == OTHER, -len(pair[1]), pair[0]))
    return Digest(analysis=analysis, note=None if analysis else note, total=len(rows), analyzed=len(analyzed),
                  groups=[DigestGroup(topic=topic, items=group) for topic, group in ordered],
                  headlines=[item for item in items.values() if item.id not in done],
                  pending=[row.id for row in rows if row.analyzed_at is None] if analysis else [])
