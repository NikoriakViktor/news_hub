"""Усе про книги: префікс і тег один раз — на роутері."""
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/books", tags=["books"])

BOOKS = {1: "Dune", 2: "Solaris"}


@router.get("")
def list_books() -> dict[int, str]:
    return BOOKS


@router.get("/{book_id}")
def get_book(book_id: int) -> dict:
    if book_id not in BOOKS:
        raise HTTPException(404, f"книги {book_id} немає")
    return {"id": book_id, "title": BOOKS[book_id]}
