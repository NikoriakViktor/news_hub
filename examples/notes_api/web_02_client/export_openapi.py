"""Записати контракт API у файл openapi.json: python export_openapi.py

Файл лежить у git. Змінилось API → зміниться файл → зміну видно в git diff і в pull request.
З нього ж генерується клієнт для сторінки: cd frontend && npm run client
"""
import json
from pathlib import Path

from notes_app.main import app

CONTRACT = Path("openapi.json")

if __name__ == "__main__":
    CONTRACT.write_text(json.dumps(app.openapi(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{CONTRACT}: {len(app.openapi()['paths'])} адрес")
