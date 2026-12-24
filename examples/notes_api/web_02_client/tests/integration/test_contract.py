"""Контракт API: openapi.json у git — це обіцянка всім клієнтам. Змінити її непомітно не вийде."""
import json
from pathlib import Path

HINT = ("API змінилося, а openapi.json — ні. Якщо зміна навмисна: python export_openapi.py, "
        "потім cd frontend && npm run client && npm run build. І попередь тих, хто користується API.")


def test_contract_is_up_to_date(app) -> None:
    saved = json.loads(Path("openapi.json").read_text(encoding="utf-8"))
    assert app.openapi() == saved, HINT


def test_operation_ids_are_unique_function_names(app) -> None:
    """operationId — ім'я функції, тож дві функції з однаковим ім'ям зламали б клієнта."""
    ids = [operation["operationId"] for path in app.openapi()["paths"].values() for operation in path.values()]
    assert len(ids) == len(set(ids))
    assert {"list_notes", "create_note", "login"} <= set(ids)
