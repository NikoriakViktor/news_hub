"""Залежності ендпоінтів: те, що FastAPI робить ПЕРЕД ендпоінтом.

Хто від чого залежить (крок 3 auth):

    get_engine             ← нічого; scope="lifespan" — один раз під час старту (db.py)
    get_redis              ← нічого; scope="lifespan" — один раз під час старту (cache.py)
    get_session            ← get_engine; на кожен запит (db.py)
    get_user_storage       ← get_session
    get_current_user       ← токен із заголовка Authorization (oauth2_scheme) + get_user_storage
    get_cached_storage     ← get_session, get_redis, get_current_user: нотатки ЛИШЕ цього користувача
    get_note_or_404        ← note_id (шлях) + get_cached_storage: чужа нотатка → 404

FastAPI викликає get_session і get_current_user ОДИН раз за запит, хоч на них посилаються кілька залежностей.
Імена StorageDep і NoteDep ті самі, що й раніше, тому routers/notes.py не змінився.
"""
from typing import Annotated

from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from .cache import CachedNoteStorage, NoteCache, RedisDep
from .db import SessionDep
from .request_log import log_step
from .schemas import Note, User
from .security import read_token
from .storage import NoteStorage, UserStorage






def get_user_storage(session: SessionDep) -> UserStorage:
    """Користувачі — без кешу: їх читають рідко, а застарілий хеш пароля в кеші був би небезпечним."""
    return UserStorage(session)


UserStorageDep = Annotated[UserStorage, Depends(get_user_storage)]


# ── Крок 2 auth: хто робить запит ─────────────────────────────────────────────
# OAuth2PasswordBearer читає заголовок "Authorization: Bearer <токен>".
# Немає заголовка → 401 одразу. tokenUrl — куди /docs надсилає логін і пароль (кнопка Authorize).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], users: UserStorageDep) -> User:
    """Користувач з токена. Підпис не той, час вийшов, користувача вже немає → 401."""
    username = read_token(token)
    row = users.get_by_username(username) if username else None
    if row is None:
        raise HTTPException(
            status_code=401,
            detail="Потрібен дійсний токен: POST /token",
            headers={"WWW-Authenticate": "Bearer"},          # стандарт: каже клієнту, ЯК увійти
        )
    log_step("залежність get_current_user", username=row.username)
    return User.model_validate(row)


CurrentUser = Annotated[User, Depends(get_current_user)]


# ── Крок 3 auth: сховище — лише нотатки поточного користувача ─────────────────
def get_cached_storage(session: SessionDep, redis: RedisDep, user: CurrentUser) -> NoteStorage:
    """Сховище на один запит: сесія цього запиту + кеш у Redis + власник з токена."""
    return CachedNoteStorage(session, NoteCache(redis, user.id), owner_id=user.id)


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
