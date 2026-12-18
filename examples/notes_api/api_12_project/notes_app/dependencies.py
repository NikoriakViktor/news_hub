"""Залежності ендпоінтів: те, що FastAPI робить ПЕРЕД ендпоінтом.

Хто від чого залежить:

    get_storage            ← нічого; scope="lifespan" — одна на весь час роботи сервера
    get_note_or_404        ← note_id (шлях) + get_storage

    GET    /notes          ← get_storage                       + модель параметрів Pagination (не залежність)
    GET    /notes/{id}     ← get_note_or_404 ← get_storage
    POST   /notes          ← get_storage                       + тіло NoteCreate
    PATCH  /notes/{id}     ← get_note_or_404 ← get_storage     + тіло NoteUpdate
    DELETE /notes/{id}     ← get_note_or_404, get_storage

`get_storage` лежить у storage.py поруч зі сховищем; тут — підключення і те, що потрібно лише ендпоінтам.
"""
from typing import Annotated

from fastapi import Depends, HTTPException

from .request_log import log_step
from .schemas import Note
from .storage import NoteStorage, get_storage

# Сховище: одне на весь час роботи сервера (scope="lifespan"), а не нове на кожен запит
StorageDep = Annotated[NoteStorage, Depends(get_storage, scope="lifespan")]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    """Нотатка за `note_id` зі шляху або 404. Залежить від get_storage."""
    log_step("залежність get_note_or_404", note_id=note_id)
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
