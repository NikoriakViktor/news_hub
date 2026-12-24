"""Адмінка: перевірка доступу один раз — на роутері, а не в кожному маршруті."""
from typing import Annotated

from fastapi import APIRouter, Depends

from ..dependencies import require_admin

router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def stats() -> dict:
    return {"notes": 2}


@router.post("/reindex")
def reindex() -> dict:
    return {"ok": True}
