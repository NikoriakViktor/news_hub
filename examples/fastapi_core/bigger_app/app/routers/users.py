"""Користувачі: залежність на роутері діє на всі його маршрути."""
from fastapi import APIRouter

from ..dependencies import UserDep

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def me(user: UserDep) -> dict:
    return {"user": user}
