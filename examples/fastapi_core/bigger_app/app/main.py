"""Точка входу: лише збирає застосунок з роутерів."""
from fastapi import FastAPI

from .routers import admin, notes, users

app = FastAPI(title="Нотатки")
app.include_router(notes.router)
app.include_router(users.router)
app.include_router(admin.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}
