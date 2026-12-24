"""HTTP-кеш на боці клієнта: Cache-Control, ETag і 304 Not Modified. FastAPI сам цього не робить."""
import hashlib
import json
from typing import Annotated

from fastapi import FastAPI, Header, HTTPException, Response
from pydantic import BaseModel

app = FastAPI(title="Нотатки")
SHARED = {1: {"id": 1, "title": "Рецепт борщу"}}        # нотатки, відкриті за посиланням для всіх


class Note(BaseModel):
    id: int
    title: str


@app.get("/shared/{note_id}", response_model=Note)
def get_shared_note(note_id: int, response: Response,
                    if_none_match: Annotated[str | None, Header()] = None) -> dict | Response:
    if note_id not in SHARED:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    body = json.dumps(SHARED[note_id], ensure_ascii=False, sort_keys=True).encode()
    etag = '"' + hashlib.sha256(body).hexdigest()[:16] + '"'            # «відбиток» поточної версії
    headers = {"ETag": etag, "Cache-Control": "public, max-age=60"}     # 60 с можна не питати взагалі
    if if_none_match == etag:                                            # у клієнта та сама версія
        return Response(status_code=304, headers=headers)               # тіла немає — лише «не змінилось»
    response.headers.update(headers)
    return SHARED[note_id]


@app.get("/users/me")
def read_me(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "private, no-store"              # особисте — у спільний кеш ні
    return {"username": "olena"}
