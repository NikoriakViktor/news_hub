"""Залежності ендпоінтів: те, що FastAPI робить ПЕРЕД ендпоінтом.

Хто від чого залежить:

    get_engine             ← нічого; scope="lifespan" — один раз під час старту (db.py)
    get_session            ← get_engine; на кожен запит (db.py)
    get_redis              ← нічого; scope="lifespan" — один раз під час старту (cache.py)
    get_cached_storage     ← get_session, get_redis; на кожен запит: CachedNoteStorage (cache.py)
    get_note_or_404        ← note_id (шлях) + get_cached_storage

    GET    /notes          ← get_cached_storage            + модель параметрів Pagination (не залежність)
    GET    /notes/{id}     ← get_note_or_404 ← get_cached_storage
    POST   /notes          ← get_cached_storage            + тіло NoteCreate
    PATCH  /notes/{id}     ← get_note_or_404 ← get_cached_storage + тіло NoteUpdate
    DELETE /notes/{id}     ← get_note_or_404, get_cached_storage

Порівняно з кроками 1–2 middleware змінився лише StorageDep: замість NoteStorage — CachedNoteStorage
(cache.py), той самий клас з кешем. Імена StorageDep і NoteDep ті самі, тому routers/notes.py не змінився.
"""
from typing import Annotated

from fastapi import Depends, HTTPException

from .cache import CachedNoteStorage, NoteCache, RedisDep
from .db import SessionDep
from .request_log import log_step
from .schemas import Note
from .storage import NoteStorage, UserStorage


def get_cached_storage(session: SessionDep, redis: RedisDep) -> NoteStorage:
    """Сховище на один запит: сесія цього запиту + кеш у Redis (один клієнт на весь сервер)."""
    return CachedNoteStorage(session, NoteCache(redis))


# Ім'я StorageDep те саме, тому routers/notes.py не змінився жодним символом
StorageDep = Annotated[NoteStorage, Depends(get_cached_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    """Нотатка за `note_id` зі шляху або 404. Залежить від get_cached_storage."""
    log_step("залежність get_note_or_404", note_id=note_id)
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]


def get_user_storage(session: SessionDep) -> UserStorage:
    """Користувачі — без кешу: їх читають рідко, а застарілий хеш пароля в кеші був би небезпечним."""
    return UserStorage(session)


UserStorageDep = Annotated[UserStorage, Depends(get_user_storage)]
