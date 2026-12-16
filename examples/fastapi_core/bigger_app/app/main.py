"""Точка входу: лише збирає застосунок з роутерів."""
from fastapi import FastAPI

from .routers import admin, books, users

app = FastAPI(title="Бібліотека")
app.include_router(books.router)
app.include_router(users.router)
app.include_router(admin.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}
