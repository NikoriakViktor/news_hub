"""Кеш списку нотаток у Redis: однаковий запит удруге — без SQL.

    get_redis           ОДИН раз під час старту (scope="lifespan"): клієнт Redis; REDIS_URL не задано — Redis у пам'яті
    NoteCache           ключ, прочитати, записати, «забути все» (нова версія)
    CachedNoteStorage   те саме сховище, але list спершу дивиться в кеш, а create/update/delete скидають кеш

Як скидаємо кеш: не шукаємо й не видаляємо старі ключі, а збільшуємо номер версії `notes:version`.
Номер версії — частина кожного ключа, тож після INCR старі ключі вже ніхто не прочитає,
а Redis сам видалить їх через TTL (60 с).

    notes:1:version                                         → 3        (1 — owner_id, крок 3 auth)
    notes:1:list:v3:done=None&limit=10&search=&skip=0       → [{"id": 1, ...}, ...]   (живе 60 с)

Django — те саме вбудованим кешем (settings.CACHES з BACKEND django.core.cache.backends.redis.RedisCache):
    cache.get(key) / cache.set(key, value, timeout=60) / cache.incr(key)
"""
import json
import os
from urllib.parse import urlencode
from collections.abc import Iterator
from typing import Annotated

import fakeredis
from fastapi import Depends
from redis import Redis
from sqlalchemy.orm import Session

from .request_log import log_step
from .schemas import Note, NoteCreate
from .storage import NoteStorage

CACHE_TTL = 60                      # секунд: скільки живе один збережений список


def get_redis() -> Iterator[Redis]:
    """Під час старту: підключення до Redis. Під час зупинки: закрити."""
    url = os.environ.get("REDIS_URL")
    if url:
        client = Redis.from_url(url, decode_responses=True)    # decode_responses: str замість bytes
        client.ping()                                         # Redis не запущений → помилка одразу під час старту
        log_step("залежність get_redis: підключились до Redis", url=url)
    else:
        client = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
        log_step("залежність get_redis: REDIS_URL не задано — Redis у пам'яті процесу (fakeredis)")
    try:
        yield client
    finally:
        client.close()
        log_step("залежність get_redis: закрили підключення (зупинка сервера)")


RedisDep = Annotated[Redis, Depends(get_redis, scope="lifespan")]


class NoteCache:
    """Збережені списки нотаток ОДНОГО користувача. Значення в Redis — рядок JSON.

    Крок 3 auth: у ключі — owner_id. Без нього Тарас отримав би з кешу список Олени:
    той самий ?limit=10 → той самий ключ → чужі нотатки. Версія теж своя: зміна в Олени не скидає кеш Тараса.
    """

    def __init__(self, redis: Redis, owner_id: int) -> None:
        self.redis = redis
        self.owner_id = owner_id
        self.VERSION_KEY = f"notes:{owner_id}:version"

    def key(self, **params: object) -> str:
        """Ключ = версія + параметри запиту. sorted: порядок параметрів не впливає на ключ."""
        version = int(self.redis.get(self.VERSION_KEY) or 0)
        return f"notes:{self.owner_id}:list:v{version}:" + urlencode(sorted(params.items()))

    def get(self, key: str) -> list[dict] | None:
        raw = self.redis.get(key)
        log_step(f"Redis  GET {key} → {'є (HIT)' if raw is not None else 'немає (MISS)'}")
        return None if raw is None else json.loads(raw)

    def set(self, key: str, notes: list[dict]) -> None:
        self.redis.set(key, json.dumps(notes, ensure_ascii=False), ex=CACHE_TTL)
        log_step(f"Redis  SET {key} EX {CACHE_TTL}")

    def invalidate(self) -> None:
        version = self.redis.incr(self.VERSION_KEY)
        log_step(f"Redis  INCR {self.VERSION_KEY} → {version}   (старі списки більше не читаються)")


class CachedNoteStorage(NoteStorage):
    """NoteStorage з кешем. Ендпоінти не знають про кеш: для них це те саме сховище."""

    def __init__(self, session: Session, cache: NoteCache, owner_id: int) -> None:
        super().__init__(session, owner_id)
        self.cache = cache

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        key = self.cache.key(search=search, done=done, skip=skip, limit=limit)
        cached = self.cache.get(key)
        if cached is not None:
            return [Note(**note) for note in cached]              # без SQL
        notes = super().list(search=search, done=done, skip=skip, limit=limit)
        self.cache.set(key, [note.model_dump() for note in notes])
        return notes

    # Запис: спершу база (commit усередині методу), потім — скинути кеш.
    def create(self, data: NoteCreate) -> Note:
        note = super().create(data)
        self.cache.invalidate()
        return note

    def update(self, note_id: int, changes: dict) -> Note:
        note = super().update(note_id, changes)
        self.cache.invalidate()
        return note

    def delete(self, note_id: int) -> None:
        super().delete(note_id)
        self.cache.invalidate()
