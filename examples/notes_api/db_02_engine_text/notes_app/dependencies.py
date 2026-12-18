"""Залежності ендпоінтів: те, що FastAPI робить ПЕРЕД ендпоінтом.

Хто від чого залежить:

    get_engine             ← нічого; scope="lifespan" — один раз під час старту (db.py)
    get_connection         ← get_engine; на кожен запит (db.py)
    get_storage            ← get_connection; на кожен запит (storage.py)
    get_note_or_404        ← note_id (шлях) + get_storage

    GET    /notes          ← get_storage                       + модель параметрів Pagination (не залежність)
    GET    /notes/{id}     ← get_note_or_404 ← get_storage
    POST   /notes          ← get_storage                       + тіло NoteCreate
    PATCH  /notes/{id}     ← get_note_or_404 ← get_storage     + тіло NoteUpdate
    DELETE /notes/{id}     ← get_note_or_404, get_storage

Порівняно з кроком 1 цей файл не змінився. Порівняно з api_12_project змінився лише StorageDep: сховище тепер не одне на весь сервер,
а нове на кожен запит — над з'єднанням цього запиту. Імена StorageDep і NoteDep ті самі,
тому routers/notes.py не змінився жодним символом.
"""
from typing import Annotated

from fastapi import Depends, HTTPException

from .request_log import log_step
from .schemas import Note
from .storage import NoteStorage, get_storage

# Сховище: нове на кожен запит, над з'єднанням цього запиту (крок 12: одне на весь сервер)
StorageDep = Annotated[NoteStorage, Depends(get_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    """Нотатка за `note_id` зі шляху або 404. Залежить від get_storage."""
    log_step("залежність get_note_or_404", note_id=note_id)
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
