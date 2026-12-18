"""Знімок стрічки rbc.ua — 168 новин, зібраних `parse_rbc_news` (файл data/rbc_news_snapshot.json).

Коли сайт недоступний або немає мережі, агрегатор працює на цьому знімку.
"""
import json
from pathlib import Path

SNAPSHOT = Path(__file__).resolve().parent.parent / "data" / "rbc_news_snapshot.json"


def load_snapshot(path: Path = SNAPSHOT) -> list[dict]:
    """JSON-файл → список словників. Що всередині — ніхто не перевіряє."""
    return json.loads(path.read_text(encoding="utf-8"))
