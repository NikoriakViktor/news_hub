"""Живе оновлення стрічки через WebSocket (крок 9): `GET /ws/news` — для Mini App.

Після кожного збору, що зберіг нові новини (`POST /api/scrape`, фонова задача, RSS-джерело, підписаний webhook,
збирач за розкладом), сервер надсилає їх кожному підключеному клієнту одним JSON:
`{"type": "news", "items": [{"id": 1, "title": "…", "url": "…", "lead": "…", "brief": null}]}`. Раз на `PING_EVERY` секунд — `{"type": "ping"}`:
проксі (nginx) і мобільні мережі закривають «мовчазні» з'єднання.

Чому Redis pub/sub, а не просто список з'єднань: процесів API може бути кілька (воркери uvicorn, кілька
контейнерів). Новину зберіг один процес, а клієнт підключений до іншого. Тому збір **публікує** в канал Redis,
а кожен процес API **слухає** канал (`listen`) і розсилає своїм клієнтам (`ConnectionManager`).

Читання стрічки публічне (як `GET /api/news`) — токен не потрібен. Але браузер підключається до WebSocket з
будь-якої сторінки в інтернеті, тож перевіряємо заголовок `Origin`: дозволено той самий хост, що й API, і
адреси з `LIVE_ALLOWED_ORIGINS` (через кому). Клієнти без браузера (`Origin` немає) — дозволено.
З'єднань на процес — не більше `LIVE_MAX_CONNECTIONS` (за замовчуванням 200), далі — закриття з кодом 1013.
"""
import asyncio
import json
import logging
import os
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from redis.asyncio import Redis
from starlette.websockets import WebSocket, WebSocketDisconnect

from .repository import NewNews

logger = logging.getLogger("news_hub")

CHANNEL = "news:live"
PING_EVERY = 25.0                     # секунд
MAX_CONNECTIONS = int(os.getenv("LIVE_MAX_CONNECTIONS", "200"))


def load_allowed_origins(env: Mapping[str, str] = os.environ) -> frozenset[str]:
    """LIVE_ALLOWED_ORIGINS=https://news.example,https://t.me → множина «схема://хост[:порт]» без «/» у кінці."""
    return frozenset(item.strip().rstrip("/") for item in env.get("LIVE_ALLOWED_ORIGINS", "").split(",")
                     if item.strip())


def origin_allowed(origin: str | None, host: str | None, allowed: frozenset[str]) -> bool:
    """Немає Origin — не браузер (curl, тест) → можна. Той самий хост, що й API, або зі списку → можна."""
    if origin is None:
        return True
    if origin.rstrip("/") in allowed:
        return True
    return host is not None and urlsplit(origin).netloc == host


def news_message(news: Sequence[NewNews]) -> str:
    """event_id ≠ id — ще одне джерело вже відомої події (Mini App не показує її другою карткою)."""
    return json.dumps({"type": "news", "items": [{"id": item.id, "title": item.title, "url": item.url,
                                                  "source": item.source, "lang": item.lang,
                                                  "event_id": item.event_id or item.id,
                                                  "lead": item.lead or None, "brief": item.brief or None}
                                                 for item in news]}, ensure_ascii=False)


async def publish_news(redis: Redis, news: Sequence[NewNews]) -> int:
    """Нові новини → канал Redis. Повертає, скільки процесів API їх отримали."""
    if not news:
        return 0
    receivers: int = await redis.publish(CHANNEL, news_message(news))
    return receivers


class ConnectionManager:
    """Клієнти WebSocket цього процесу. Розсилка не зупиняється через одного «мертвого» клієнта."""

    def __init__(self, max_connections: int = MAX_CONNECTIONS) -> None:
        self.max_connections = max_connections
        self.active: set[WebSocket] = set()

    def full(self) -> bool:
        return len(self.active) >= self.max_connections

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.active.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.active.discard(websocket)

    async def broadcast(self, text: str) -> int:
        sent = 0
        for websocket in list(self.active):
            try:
                await websocket.send_text(text)
                sent += 1
            except Exception:                         # клієнт зник між повідомленнями — прибираємо
                self.disconnect(websocket)
        return sent


async def listen(redis: Redis, manager: ConnectionManager, ready: asyncio.Event | None = None) -> None:
    """Фонова задача lifespan: канал Redis → усі клієнти цього процесу. Зупиняється скасуванням."""
    pubsub = redis.pubsub()
    await pubsub.subscribe(CHANNEL)
    if ready is not None:
        ready.set()
    try:
        while True:
            message = await pubsub.get_message(ignore_subscribe_messages=True, timeout=1.0)
            task = asyncio.current_task()
            if task is not None and task.cancelling():
                # Скасування могло «загубитись» у клієнті: у Python 3.11 asyncio.wait_for (ним чекає, зокрема,
                # fakeredis) ковтає cancel(), якщо той збігся з тайм-аутом читання, — і get_message повертає None.
                raise asyncio.CancelledError
            if message is None:
                await asyncio.sleep(0.05)
                continue
            data = message["data"]
            await manager.broadcast(data.decode() if isinstance(data, bytes) else str(data))
    finally:
        await pubsub.unsubscribe(CHANNEL)
        await pubsub.aclose()


async def serve(websocket: WebSocket, manager: ConnectionManager, allowed: frozenset[str],
                ping_every: float = PING_EVERY) -> None:
    """Одне з'єднання: перевірка Origin і ліміту → accept → ping, доки клієнт не відключиться."""
    if not origin_allowed(websocket.headers.get("origin"), websocket.headers.get("host"), allowed):
        logger.warning("ws: Origin %s не дозволено", websocket.headers.get("origin"))
        await websocket.close(code=1008)              # policy violation: до accept → у рукостисканні 403
        return
    if manager.full():
        await websocket.close(code=1013)              # try again later
        return
    await manager.connect(websocket)
    try:
        await websocket.send_text(json.dumps({"type": "hello", "clients": len(manager.active)}))
        while True:
            try:
                await asyncio.wait_for(websocket.receive_text(), timeout=ping_every)
            except asyncio.TimeoutError:
                await websocket.send_text('{"type": "ping"}')
    except WebSocketDisconnect:
        pass
    finally:
        manager.disconnect(websocket)
