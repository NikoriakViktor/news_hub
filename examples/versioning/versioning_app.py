"""Три способи версіонувати API на тих самих даних: шлях (/api/v1, /api/v2), заголовок, параметр.

    fastapi dev versioning_app.py              # /docs — обидві версії поруч
    python versioning_demo.py
"""
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, Header, HTTPException, Query, Response
from pydantic import BaseModel

Status = Literal["new", "in_progress", "done"]
NOTES = {1: {"id": 1, "title": "Купити молоко", "status": "in_progress"}}   # одне сховище для всіх версій


class NoteV1(BaseModel):          # старий контракт: виконано чи ні
    id: int
    title: str
    done: bool


class NoteV2(BaseModel):          # новий контракт: три стани замість двох
    id: int
    title: str
    status: Status


def load(note_id: int) -> dict:
    if note_id not in NOTES:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


def to_v1(note: dict) -> NoteV1:
    return NoteV1(id=note["id"], title=note["title"], done=note["status"] == "done")


# --- 1. Версія в шляху: окремий роутер на версію --------------------------------------------
v1 = APIRouter(prefix="/v1", tags=["v1"], deprecated=True)     # deprecated → позначка в OpenAPI і /docs
v2 = APIRouter(prefix="/v2", tags=["v2"])


@v1.get("/notes/{note_id}")
def get_note_v1(note_id: int, response: Response) -> NoteV1:
    response.headers["Deprecation"] = "@1793491200"     # RFC 9745: застаріла з 2026-11-01 (unix-час)
    response.headers["Sunset"] = "Thu, 01 Jul 2027 00:00:00 GMT"   # RFC 8594: коли її вимкнуть
    response.headers["Link"] = f'</api/v2/notes/{note_id}>; rel="successor-version"'
    return to_v1(load(note_id))


@v2.get("/notes/{note_id}")
def get_note_v2(note_id: int) -> NoteV2:
    return NoteV2(**load(note_id))


api = APIRouter(prefix="/api")
api.include_router(v1)
api.include_router(v2)
app = FastAPI(title="Нотатки")
app.include_router(api)


# --- 2. Версія в заголовку: одна адреса, відповідь залежить від заголовка -------------------
@app.get("/notes/{note_id}", tags=["header"])
def get_note_by_header(
    note_id: int,
    response: Response,
    x_api_version: Annotated[Literal["1", "2"], Header()] = "2",
) -> NoteV1 | NoteV2:
    response.headers["Vary"] = "X-API-Version"          # кеш мусить розрізняти відповіді за цим заголовком
    note = load(note_id)
    return to_v1(note) if x_api_version == "1" else NoteV2(**note)


# --- 3. Версія в параметрі запиту ------------------------------------------------------------
@app.get("/q/notes/{note_id}", tags=["query"])
def get_note_by_query(note_id: int, version: Annotated[Literal["1", "2"], Query()] = "2") -> NoteV1 | NoteV2:
    note = load(note_id)
    return to_v1(note) if version == "1" else NoteV2(**note)
