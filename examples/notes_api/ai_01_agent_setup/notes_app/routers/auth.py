"""Вхід: логін і пароль → токен доступу (JWT).

POST /token — тіло ФОРМОЮ, не JSON: username=olena&password=Sup3r-secret!  (так велить стандарт OAuth2;
саме так надсилає кнопка Authorize у /docs). У requests: data={...}, а не json={...}.

    правильний пароль         → 200 {"access_token": "eyJ...", "token_type": "bearer"}
    немає імені / не той пароль → 401 з ОДНАКОВИМ текстом: не підказуємо, яке ім'я існує

Django + DRF: POST /api/token/ (simplejwt) — JSON {"username", "password"} → {"access", "refresh"}.
"""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm

from ..dependencies import UserStorageDep
from ..request_log import log_step
from ..schemas import Token
from ..security import DUMMY_HASH, create_access_token, verify_password

router = APIRouter(tags=["auth"])


@router.post("/token", summary="Увійти: отримати токен",
             responses={401: {"description": "Невірне ім'я або пароль"}})
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], users: UserStorageDep) -> Token:
    """Перевіряє пароль за хешем і видає access-токен на ACCESS_TOKEN_MINUTES хвилин."""
    log_step("ендпоінт login", username=form.username)
    row = users.get_by_username(form.username)
    # Немає користувача — все одно рахуємо хеш (DUMMY_HASH), щоб час відповіді не видав, що імені немає
    password_ok = verify_password(form.password, row.password_hash if row else DUMMY_HASH)
    if row is None or not password_ok:
        raise HTTPException(status_code=401, detail="Невірне ім'я або пароль",
                            headers={"WWW-Authenticate": "Bearer"})
    return Token(access_token=create_access_token(row.username))
