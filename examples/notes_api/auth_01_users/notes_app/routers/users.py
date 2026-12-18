"""Роутер користувачів. Крок 1 auth: лише реєстрація.

POST /users {"username": "marta", "password": "..."} → 201 {"id": 3, "username": "marta"}
    пароль → хеш Argon2 (security.py) → таблиця users; у відповіді ні пароля, ні хешу (модель User)
    ім'я зайняте → 409

Django: форма UserCreationForm або User.objects.create_user(username, password=...) — той самий хеш замість пароля.
"""
from fastapi import APIRouter, HTTPException

from ..dependencies import UserStorageDep
from ..request_log import log_step
from ..schemas import User, UserCreate

router = APIRouter(prefix="/users", tags=["users"])


@router.post("", status_code=201, summary="Зареєструватися",
             responses={409: {"description": "Це ім'я вже зайняте"}})
def register(data: UserCreate, users: UserStorageDep) -> User:
    """Створює користувача. Пароль зберігається лише як хеш; у відповіді його немає."""
    log_step("ендпоінт register", username=data.username)          # пароль у журнал не пишемо
    if users.get_by_username(data.username) is not None:
        raise HTTPException(status_code=409, detail=f"Ім'я {data.username} вже зайняте")
    return users.create(data)
