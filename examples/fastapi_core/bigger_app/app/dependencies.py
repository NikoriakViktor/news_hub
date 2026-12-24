"""Спільні залежності: їх імпортують роутери, а не main.py."""
from typing import Annotated

from fastapi import Depends, Header, HTTPException


TOKENS = {"secret": "olena", "admin-secret": "admin"}    # у справжньому застосунку — JWT (Частина VIII)


def get_current_user(x_token: Annotated[str, Header()]) -> str:
    if x_token not in TOKENS:
        raise HTTPException(401, "невірний токен")
    return TOKENS[x_token]


def require_admin(user: Annotated[str, Depends(get_current_user)]) -> str:
    if user != "admin":
        raise HTTPException(403, "лише для адміна")
    return user


UserDep = Annotated[str, Depends(get_current_user)]
