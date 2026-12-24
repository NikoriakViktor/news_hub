"""Rate limit: не більше RATE_LIMIT змін (POST, PATCH, DELETE) за RATE_WINDOW секунд з однієї адреси.

Алгоритм — фіксоване вікно: лічильник у Redis, який живе RATE_WINDOW секунд.

    rate:write:127.0.0.1  → 1, 2, 3 …  (TTL 60 с; ключ зник — нове вікно, лічба з нуля)

    INCR   key            +1; якщо ключа не було — створює зі значенням 1
    EXPIRE key 60 NX      TTL лише новому ключу (NX — «якщо TTL ще немає»)
    TTL    key            скільки секунд до нового вікна → заголовок Retry-After

Три команди йдуть однією транзакцією (MULTI … EXEC): або всі, або жодна.
Якби EXPIRE ішов окремо і сервер упав між INCR та EXPIRE, ключ лишився б без TTL — і блокував би назавжди.

Чому залежність, а не middleware:
    - ліміт потрібен лише змінам нотаток, а не /docs чи /health — залежність підключаємо саме туди;
    - залежність бачить /docs: відповідь 429 описана там;
    - middleware — async; синхронний клієнт Redis заблокував би весь сервер (потрібен був би redis.asyncio).

Django: у самому Django rate limit немає; у DRF — throttling на рівні view (throttle_classes,
DEFAULT_THROTTLE_RATES = {"anon": "5/min"}), тобто теж «залежність» конкретних ендпоінтів, а не MIDDLEWARE.
"""
import os

from fastapi import HTTPException, Request, Response
from redis import Redis

from .cache import RedisDep
from .request_log import log_step

RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "5"))       # скільки змін
RATE_WINDOW = int(os.environ.get("RATE_WINDOW", "60"))    # за скільки секунд


class RateLimiter:
    """Лічильник на ключ «дія + адреса клієнта», що живе window секунд."""

    def __init__(self, redis: Redis, limit: int = RATE_LIMIT, window: int = RATE_WINDOW) -> None:
        self.redis, self.limit, self.window = redis, limit, window

    def hit(self, client: str, action: str) -> tuple[bool, int, int]:
        """+1 до лічильника. Повертає (дозволено?, скільки запитів у вікні, секунд до нового вікна)."""
        key = f"rate:{action}:{client}"
        with self.redis.pipeline(transaction=True) as pipe:        # MULTI … EXEC
            pipe.incr(key)
            pipe.expire(key, self.window, nx=True)
            pipe.ttl(key)
            count, _, ttl = pipe.execute()
        log_step(f"Redis  INCR {key} → {count}   TTL {ttl} с   (ліміт {self.limit})")
        return count <= self.limit, count, ttl


def limit_writes(request: Request, response: Response, redis: RedisDep) -> None:
    """Залежність усіх ендпоінтів /notes. GET пропускає; зміни рахує; понад ліміт — 429."""
    if request.method == "GET":
        return
    limiter = RateLimiter(redis)
    client = request.client.host if request.client else "unknown"
    allowed, count, ttl = limiter.hit(client, "write")
    remaining = max(limiter.limit - count, 0)
    if not allowed:
        log_step(f"залежність limit_writes: ліміт для {client} вичерпано → 429")
        raise HTTPException(
            status_code=429,
            detail=f"Забагато змін: не більше {limiter.limit} за {limiter.window} с. Спробуй через {ttl} с.",
            headers={"Retry-After": str(ttl), "X-RateLimit-Limit": str(limiter.limit), "X-RateLimit-Remaining": "0"},
        )
    # response тут — «чернетка» заголовків: FastAPI перенесе їх у справжню відповідь ендпоінта
    response.headers["X-RateLimit-Limit"] = str(limiter.limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)


# ── Крок 4 auth: перебір паролів ──────────────────────────────────────────────
# Без ліміту на /token можна перебирати паролі тисячами за хвилину. Рахуємо КОЖНУ спробу входу,
# і вдалу, і невдалу, — як ScopedRateThrottle у Django + DRF (5 спроб за хвилину з однієї адреси).
LOGIN_LIMIT = int(os.environ.get("LOGIN_LIMIT", "5"))
LOGIN_WINDOW = int(os.environ.get("LOGIN_WINDOW", "60"))


def limit_login(request: Request, redis: RedisDep) -> None:
    """Залежність POST /token: понад LOGIN_LIMIT спроб за LOGIN_WINDOW с з однієї адреси → 429."""
    limiter = RateLimiter(redis, limit=LOGIN_LIMIT, window=LOGIN_WINDOW)
    client = request.client.host if request.client else "unknown"
    allowed, _, ttl = limiter.hit(client, "login")
    if not allowed:
        log_step(f"залежність limit_login: спроби входу для {client} вичерпано → 429")
        raise HTTPException(
            status_code=429,
            detail=f"Забагато спроб входу: не більше {limiter.limit} за {limiter.window} с. Спробуй через {ttl} с.",
            headers={"Retry-After": str(ttl)},
        )


# ── Крок 1 LLM: виклики моделі ────────────────────────────────────────────────
# Кожен виклик коштує грошей і триває секунди. Окремий лічильник, суворіший за зміни нотаток.
LLM_LIMIT = int(os.environ.get("LLM_LIMIT", "5"))
LLM_WINDOW = int(os.environ.get("LLM_WINDOW", "60"))


def limit_llm(request: Request, redis: RedisDep) -> None:
    """Залежність роутера /assistant: не більше LLM_LIMIT викликів моделі за LLM_WINDOW секунд з адреси."""
    limiter = RateLimiter(redis, limit=LLM_LIMIT, window=LLM_WINDOW)
    client = request.client.host if request.client else "unknown"
    allowed, _count, ttl = limiter.hit(client, "llm")
    if not allowed:
        log_step(f"залежність limit_llm: ліміт викликів моделі для {client} вичерпано → 429")
        raise HTTPException(status_code=429, headers={"Retry-After": str(ttl)},
                            detail=f"Забагато запитів до помічника: не більше {LLM_LIMIT} за {LLM_WINDOW} с.")
