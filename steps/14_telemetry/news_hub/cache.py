"""Redis для агрегатора: клієнт і кеш стрічки (cache-aside).

Клієнт — `backend/core/redis.py` стартового шаблону бекенду.
Рефакторинг кроку 4:
- замість глобальної змінної `_redis_pool` — клієнт у `app.state`, створюється в `lifespan`, дістається
  через `Depends(get_redis)` (так його можна підмінити в тестах);
- `REDIS_URL=fakeredis://` — Redis у пам'яті процесу (пакет fakeredis) для тестів і локального запуску без сервера.

Інвалідація — через **версію**: ключі кешу містять номер `news:version`; будь-який запис у новини
збільшує версію (`INCR`), і старі ключі просто перестають читатися, а TTL їх прибирає.
Не треба шукати й видаляти ключі за шаблоном (`KEYS news:*` блокує Redis на великих базах).

Redis — прискорення, а не джерело правди: недоступний Redis — це промах кешу, а не 500. `NewsCache` ловить
`RedisError`, пише попередження в журнал і далі в цьому запиті Redis не чіпає (кожна наступна спроба чекала б
тайм-аут); дані йдуть з бази. Пропущена інвалідація безпечна: поки Redis лежить, кеш ніхто не читає, а після
повернення старі ключі живуть не довше за TTL.

Крок 14: трасування показало, що кожен запит окремо чекає ті самі 2 с. Тепер після збою процес REDIS_PAUSE
секунд читає без кешу; один запит чекає, решта — ні. Інвалідація пробує Redis завжди: пропустити її дорожче.
"""
import hashlib
import json
import logging
import os
import time
from typing import Any
from weakref import WeakKeyDictionary

from fastapi import Request
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .telemetry import outside

logger = logging.getLogger("news_hub")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_CONNECT_TIMEOUT = 2.0         # секунд: Redis на іншій машині не відповідає — не чекати хвилинами
REDIS_PAUSE = float(os.getenv("REDIS_PAUSE", "10"))                  # крок 14: після збою стільки секунд читаємо без кешу, не чекаючи його щоразу
_paused_until: "WeakKeyDictionary[Redis, float]" = WeakKeyDictionary()     # свій у кожному процесі

REDIS_SPAN = {"db.system.name": "redis"}


def make_redis(url: str = REDIS_URL) -> "Redis":
    if url.startswith("fakeredis://"):                 # лише для тестів і локального запуску
        import fakeredis
        return fakeredis.FakeAsyncRedis(decode_responses=True)
    return Redis.from_url(url, decode_responses=True, socket_connect_timeout=REDIS_CONNECT_TIMEOUT)


def get_redis(request: Request) -> "Redis":
    redis: Redis = request.app.state.redis
    return redis


def _text(value: str | bytes | None) -> str | None:
    """decode_responses=True повертає str; типи redis-py допускають і bytes."""
    return value.decode() if isinstance(value, bytes) else value


class NewsCache:
    """Cache-aside: GET → є (hit) — віддати; немає (miss) — порахувати, SET з TTL, віддати.

    Redis недоступний → кожен метод поводиться як промах: key() дає ключ, get() — None, set() і
    invalidate() нічого не роблять. Один екземпляр — на один запит (Depends), а key() — завжди перший
    виклик, тож після його помилки get() і set() у цьому запиті Redis уже не чіпають.
    """

    TTL = 60                        # секунд: скільки стрічка може «відставати» від бази
    VERSION_KEY = "news:version"

    def __init__(self, redis: "Redis") -> None:
        self._redis = redis
        self.available = time.monotonic() >= _paused_until.get(redis, 0.0)     # крок 14

    def _down(self, action: str, error: RedisError) -> None:
        self.available = False
        _paused_until[self._redis] = time.monotonic() + REDIS_PAUSE
        logger.warning("кеш: Redis недоступний (%s), працюємо без кешу: %s", action, error)

    async def key(self, name: str, params: dict[str, Any]) -> str:
        version = "0"
        try:
            if self.available:
                with outside("redis GET", **REDIS_SPAN):
                    version = _text(await self._redis.get(self.VERSION_KEY)) or "0"
        except RedisError as error:
            self._down("версія", error)
        digest = hashlib.sha1(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
        return f"news:v{version}:{name}:{digest}"

    async def get(self, key: str) -> str | None:
        if not self.available:
            return None
        try:
            with outside("redis GET", **REDIS_SPAN):
                return _text(await self._redis.get(key))
        except RedisError as error:
            self._down("GET", error)
            return None

    async def set(self, key: str, payload: str) -> None:
        if not self.available:
            return
        try:
            with outside("redis SET", **REDIS_SPAN):
                await self._redis.set(key, payload, ex=self.TTL)
        except RedisError as error:
            self._down("SET", error)

    async def invalidate(self) -> int | None:
        """Нова версія — усі старі ключі кешу більше не читаються. None — Redis недоступний."""
        try:
            with outside("redis INCR", **REDIS_SPAN):
                version: int = await self._redis.incr(self.VERSION_KEY)
        except RedisError as error:
            self._down("інвалідація", error)
            return None
        return version
