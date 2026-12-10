"""Бот — клієнт HTTP API (крок 9). Фронтенд → API → база / Redis / LLM.

Бот не має свого SQL і своєї логіки: кожна кнопка — запит до того самого FastAPI, яким користується будь-який
інший клієнт (Swagger, Postman, Mini App). Тому бот отримує ті самі перевірки, кеш, ліміти й помилки.

- Polling (`python -m news_hub.bot`) — справжній HTTP до `API_URL`.
- Webhook (бот живе в процесі API) — `httpx.ASGITransport(app)`: той самий клієнт і всі middleware, але без
  мережі й без запиту «самому собі» через nginx. Так само тести.
- Доступ: бот сам підписує короткі JWT ключем `JWT_SECRET` (`TokenSigner`): роль `bot` — службові ендпоінти й дії
  людини (id — у заголовку `X-Bot-User`, і ліміт API рахується на людину); роль `admin` — лише для людей з
  `BOT_ADMIN_IDS`. Пароля адміна бот не знає.
- Клієнт описує лише ті поля відповіді, які читає (`extra="ignore"`): API може додати поле — бот не зламається.
"""
from datetime import datetime, time
from typing import Any, Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field

from ..digest import Digest
from ..middleware import BOT_USER_HEADER
from ..security import Role, TokenSigner

DEFAULT_API_URL = "http://127.0.0.1:8000"


class ApiError(Exception):
    """Відповідь API з помилкою (або API недоступний: status 0)."""

    def __init__(self, status: int, detail: str, retry_after: int | None = None) -> None:
        super().__init__(f"{status}: {detail}")
        self.status, self.detail, self.retry_after = status, detail, retry_after


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


class EventSource(Model):
    """Інша новина тієї самої події: інший сайт, свій заголовок."""
    id: int
    title: str
    url: str
    source: str


class NewsCard(Model):
    id: int
    title: str
    url: str
    source: str
    lang: str
    published_time: time | None = None
    scraped_at: datetime
    summary: str | None = None
    ai_category: str | None = None
    sentiment: str | None = None
    keywords: list[str] | None = None
    also: list[EventSource] = Field(default_factory=list)      # GET /api/events: інші джерела події
    event_id: int | None = None                                # подія (для «🔍 Порівняти джерела»)
    original_title: str | None = None                          # світова стрічка: оригінал перекладеного заголовка
    lead: str | None = None                                    # опис зі стрічки сайту
    brief: str | None = None                                   # опис одним реченням від моделі


class WebCard(Model):
    """Стаття з мережі (GET /api/search, POST /api/ask): не з бази — без id і без аналізу."""
    title: str
    url: str
    source: str
    published: datetime | None = None
    snippet: str | None = None


class SearchOut(Model):
    variants: list[str] = Field(default_factory=list)
    items: list[NewsCard] = Field(default_factory=list)
    web: list[WebCard] = Field(default_factory=list)
    web_status: str = "off"


class Features(Model):
    analysis: bool
    provider: str | None = None
    note: str | None = None


class Stats(Model):
    total: int
    lang: dict[str, int] = Field(default_factory=dict)
    source: dict[str, int] = Field(default_factory=dict)
    ai_category: dict[str, int] = Field(default_factory=dict)
    sentiment: dict[str, int] = Field(default_factory=dict)


class AnalysisOut(Model):
    summary: str
    category: str
    sentiment: str
    keywords: list[str]


class AnalyzeOut(Model):
    source: str
    analysis: AnalysisOut


class ExplainOut(Model):
    analysis: bool
    text: str | None = None
    note: str | None = None


class DiffPoint(Model):
    point: str
    sources: list[str] = Field(default_factory=list)


class EventAnalysisOut(Model):
    """/api/events/{id}/analysis: суть, чому важливо, … і порівняння джерел (один виклик моделі на версію події)."""
    ready: bool
    note: str | None = None
    gist: str | None = None
    why: str | None = None
    who: str | None = None
    next: str | None = None
    tone: str | None = None
    actors: list[str] = Field(default_factory=list)
    compare_note: str | None = None
    agree: list[str] = Field(default_factory=list)
    differ: list[DiffPoint] = Field(default_factory=list)
    unknown: list[str] = Field(default_factory=list)


class TrendOut(Model):
    name: str
    delta: float


class PulseOut(Model):
    index: int | None = None
    sample: int = 0
    change: int | None = None


class AnalyticsOut(Model):
    """GET /api/analytics — лише те, що показує бот («📈 Тренди»)."""
    total: int
    sources: int = 0
    base_days: int = 0
    pulse: PulseOut
    rising: list[TrendOut] = Field(default_factory=list)
    falling: list[TrendOut] = Field(default_factory=list)


class DaySummaryOut(Model):
    analysis: bool
    note: str | None = None
    text: str | None = None
    state: str | None = None
    watch: list[str] = Field(default_factory=list)


class AskOut(Model):
    analysis: bool
    answer: str | None = None
    note: str | None = None
    sources: list[NewsCard] = Field(default_factory=list)
    web: list[WebCard] = Field(default_factory=list)
    web_status: str = "skipped"


class Subscription(Model):
    id: int
    keyword: str


class SubscribeOut(Model):
    id: int
    keyword: str
    created: bool


class Topic(Model):
    id: int
    text: str
    keywords: list[str]


class TopicCreated(Topic):
    created: bool
    smart: bool


class ChatSettings(Model):
    chat_id: int
    digest_enabled: bool
    digest_hour: int


class Job(Model):
    job_id: str
    status: Literal["queued", "running", "done", "failed"]
    news_found: int = 0
    news_saved: int = 0
    error: str | None = None


class ScrapeOut(Model):
    news_found: int
    news_valid: int
    news_saved: int


class Source(Model):
    id: int
    url: str
    name: str


class SourceFetch(Model):
    news_found: int
    news_saved: int


Access = Literal["public", "bot", "admin"]


class NewsHubClient:
    """Один httpx.AsyncClient на процес бота; `for_user` — «сесія» від імені конкретної людини."""

    def __init__(self, base_url: str = DEFAULT_API_URL, signer: TokenSigner | None = None,
                 transport: httpx.AsyncBaseTransport | None = None, timeout: float = 30.0) -> None:
        self._http = httpx.AsyncClient(base_url=base_url, transport=transport, timeout=timeout)
        self._signer = signer

    def for_user(self, user_id: int, admin: bool = False) -> "UserApi":
        return UserApi(self, user_id, admin)

    async def aclose(self) -> None:
        await self._http.aclose()

    def _headers(self, access: Access, user_id: int) -> dict[str, str]:
        if access == "public":
            return {}
        if self._signer is None:
            raise ApiError(503, "бот не може підписати запит: на сервері не задано JWT_SECRET і ADMIN_PASSWORD_HASH")
        role: Role = "admin" if access == "admin" else "bot"
        subject = f"tg{user_id}" if access == "admin" else "bot"
        return {"Authorization": f"Bearer {self._signer.token(subject, role)}", BOT_USER_HEADER: str(user_id)}

    async def call(self, method: str, path: str, *, access: Access = "public", user_id: int = 0,
                   params: dict[str, Any] | None = None, json: Any = None) -> Any:
        try:
            response = await self._http.request(method, path, params=params, json=json,
                                                headers=self._headers(access, user_id))
        except httpx.HTTPError as error:
            raise ApiError(0, f"API недоступний: {type(error).__name__}") from error
        if response.status_code >= 400:
            try:
                detail = response.json().get("detail", response.text)
            except ValueError:
                detail = response.text
            retry = response.headers.get("Retry-After")
            raise ApiError(response.status_code, detail if isinstance(detail, str) else "неправильний запит",
                           int(retry) if retry and retry.isdecimal() else None)
        return response.json() if response.content else None


class UserApi:
    """Запити від імені людини в Telegram: `X-Bot-User` — її id, адмінські — лише якщо вона адмін."""

    def __init__(self, client: NewsHubClient, user_id: int, admin: bool) -> None:
        self._client, self.user_id, self.admin = client, user_id, admin

    async def _call(self, method: str, path: str, access: Access = "public", **kwargs: Any) -> Any:
        if access == "admin" and not self.admin:
            raise ApiError(403, "ця дія — лише для адміністратора")
        return await self._client.call(method, path, access=access, user_id=self.user_id, **kwargs)

    # --- читання (публічне) --------------------------------------------------
    async def features(self) -> Features:
        return Features.model_validate(await self._call("GET", "/api/features"))

    async def news(self, offset: int, limit: int, topic: str = "", group: str = "") -> list[NewsCard]:
        """Стрічка бота — події, а не новини: та сама подія з кількох сайтів — одна картка.

        group — сайти реєстру: ua / world / crypto. Світ і крипто — будь-якою мовою: без моделі заголовки
        лишаються англійськими (🇬🇧), з моделлю — перекладені (lang=uk)."""
        params: dict[str, Any] = {"skip": offset, "limit": limit}
        if group not in ("world", "crypto"):
            params["lang"] = "uk"
        if group:
            params["group"] = group
        if topic:
            params["ai_category"] = topic
        return [NewsCard.model_validate(item) for item in await self._call("GET", "/api/events", params=params)]

    async def news_item(self, news_id: int) -> NewsCard:
        """Картка: новина й інші джерела її події."""
        return NewsCard.model_validate(await self._call("GET", f"/api/news/{news_id}/event"))

    async def search(self, q: str, limit: int = 8) -> SearchOut:
        """Пошук з варіантами слів і в мережі (GET /api/search, токен бота). Без токена (немає JWT_SECRET) —
        простий пошук у базі, як раніше."""
        try:
            data = await self._call("GET", "/api/search", "bot", params={"q": q, "limit": limit})
        except ApiError as error:
            if error.status not in (401, 403, 503):
                raise
            data = await self._call("GET", "/api/news/search", params={"q": q, "limit": limit, "newest": "true"})
            return SearchOut(items=[NewsCard.model_validate(item) for item in data])
        return SearchOut.model_validate(data)

    async def stats(self) -> Stats:
        return Stats.model_validate(await self._call("GET", "/api/news/stats"))

    async def digest(self) -> Digest:
        return Digest.model_validate(await self._call("GET", "/api/digest"))

    # --- LLM від імені людини --------------------------------------------------
    async def analyze(self, news_id: int) -> AnalyzeOut:
        return AnalyzeOut.model_validate(await self._call("POST", f"/api/news/{news_id}/analyze", "bot"))

    async def explain(self, news_id: int) -> ExplainOut:
        return ExplainOut.model_validate(await self._call("POST", f"/api/news/{news_id}/explain", "bot"))

    async def event_analysis(self, event_id: int, compute: bool = False) -> EventAnalysisOut:
        """compute=False — лише готовий (GET, без моделі); True — порахувати, якщо ще немає (POST, токен бота)."""
        if compute:
            data = await self._call("POST", f"/api/events/{event_id}/analysis", "bot")
        else:
            data = await self._call("GET", f"/api/events/{event_id}/analysis")
        return EventAnalysisOut.model_validate(data)

    async def analytics(self, period: str = "today") -> AnalyticsOut:
        return AnalyticsOut.model_validate(await self._call("GET", "/api/analytics", params={"period": period}))

    async def day_summary(self, period: str = "today") -> DaySummaryOut:
        data = await self._call("POST", "/api/analytics/summary", "bot", params={"period": period})
        return DaySummaryOut.model_validate(data)

    async def ask(self, question: str) -> AskOut:
        return AskOut.model_validate(await self._call("POST", "/api/ask", "bot", json={"question": question}))

    # --- службове: підписки й налаштування чату --------------------------------
    async def subscriptions(self, chat_id: int) -> list[Subscription]:
        data = await self._call("GET", f"/api/subscriptions/{chat_id}", "bot")
        return [Subscription.model_validate(item) for item in data]

    async def subscribe(self, chat_id: int, keyword: str) -> SubscribeOut:
        data = await self._call("POST", f"/api/subscriptions/{chat_id}", "bot", json={"keyword": keyword})
        return SubscribeOut.model_validate(data)

    async def unsubscribe(self, chat_id: int, subscription_id: int) -> None:
        await self._call("DELETE", f"/api/subscriptions/{chat_id}/{subscription_id}", "bot")

    async def topics(self, chat_id: int) -> list[Topic]:
        data = await self._call("GET", f"/api/subscriptions/{chat_id}/topics", "bot")
        return [Topic.model_validate(item) for item in data]

    async def add_topic(self, chat_id: int, text: str) -> TopicCreated:
        data = await self._call("POST", f"/api/subscriptions/{chat_id}/topics", "bot", json={"text": text})
        return TopicCreated.model_validate(data)

    async def delete_topic(self, chat_id: int, topic_id: int) -> None:
        await self._call("DELETE", f"/api/subscriptions/{chat_id}/topics/{topic_id}", "bot")

    async def chat_settings(self, chat_id: int) -> ChatSettings:
        return ChatSettings.model_validate(await self._call("GET", f"/api/chats/{chat_id}/settings", "bot"))

    async def save_chat_settings(self, chat_id: int, digest_enabled: bool, digest_hour: int) -> ChatSettings:
        data = await self._call("PUT", f"/api/chats/{chat_id}/settings", "bot",
                                json={"digest_enabled": digest_enabled, "digest_hour": digest_hour})
        return ChatSettings.model_validate(data)

    # --- адмін ------------------------------------------------------------------
    async def start_scrape(self, source: Literal["live", "snapshot"] = "live") -> Job:
        return Job.model_validate(await self._call("POST", "/api/scrape/jobs", "admin", json={"source": source}))

    async def scrape(self, source: Literal["live", "snapshot"] = "live") -> ScrapeOut:
        return ScrapeOut.model_validate(await self._call("POST", "/api/scrape", "admin", json={"source": source}))

    async def job(self, job_id: str) -> Job:
        return Job.model_validate(await self._call("GET", f"/api/scrape/jobs/{job_id}", "admin"))

    async def sources(self) -> list[Source]:
        return [Source.model_validate(item) for item in await self._call("GET", "/api/sources", "admin")]

    async def add_source(self, url: str, name: str) -> Source:
        return Source.model_validate(await self._call("POST", "/api/sources", "admin",
                                                      json={"url": url, "name": name}))

    async def delete_source(self, source_id: int) -> None:
        await self._call("DELETE", f"/api/sources/{source_id}", "admin")

    async def fetch_source(self, source_id: int) -> SourceFetch:
        return SourceFetch.model_validate(await self._call("POST", f"/api/sources/{source_id}/fetch", "admin"))
