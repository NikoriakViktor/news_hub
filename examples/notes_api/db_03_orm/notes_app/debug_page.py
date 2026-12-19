"""Сторінка-налагоджувач: один запит — три панелі. Для показу на занятті, як request_log.py.

    GET /                       сторінка static/index.html
    GET /debug/traces/{id}      кроки одного запиту (те саме, що в консолі): залежності, ендпоінт, SQL

Номер запиту (id) сторінка бере із заголовка відповіді X-Trace-Id, який ставить request_log.py.
Роутер нотаток для цього не змінювався: сторінка лише показує те, що вже друкується в консоль.
"""
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from .request_log import TRACES

INDEX = Path(__file__).parent / "static" / "index.html"


def mount_debug_page(app: FastAPI) -> None:
    """Підключити сторінку / і /debug/traces/{id}. У /docs їх не видно: це не частина API нотаток."""

    @app.get("/", include_in_schema=False)
    def debug_page() -> FileResponse:
        return FileResponse(INDEX)

    @app.get("/debug/traces/{trace_id}", include_in_schema=False)
    def debug_trace(trace_id: int) -> dict:
        for trace in TRACES:
            if trace["id"] == trace_id:
                return trace
        raise HTTPException(status_code=404, detail="Такого запиту вже немає в пам'яті (зберігаються останні 50)")
