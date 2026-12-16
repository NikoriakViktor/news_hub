"""Гонка «прочитати → +1 → записати» на fakeredis і на справжньому Redis. Розділ «Фейк замість моку» кроку 5.

    python fakeredis_race.py                              # лише fakeredis
    python fakeredis_race.py redis://localhost:6379/15    # ще й справжній Redis
"""
import asyncio
import sys

import fakeredis
from redis.asyncio import Redis


async def naive_hit(redis: Redis, key: str) -> None:     # прочитати → +1 → записати
    count = int(await redis.get(key) or 0) + 1
    await redis.set(key, count)


async def run(redis: Redis) -> tuple[str, str]:
    await redis.delete("naive", "atomic")
    await asyncio.gather(*(naive_hit(redis, "naive") for _ in range(10)))
    await asyncio.gather(*(redis.incr("atomic") for _ in range(10)))
    result = (await redis.get("naive"), await redis.get("atomic"))
    await redis.aclose()
    return result

print("fakeredis:     naive, atomic =", asyncio.run(run(fakeredis.FakeAsyncRedis(decode_responses=True))))
if len(sys.argv) > 1:
    print("Redis-сервер:  naive, atomic =", asyncio.run(run(Redis.from_url(sys.argv[1], decode_responses=True))))
