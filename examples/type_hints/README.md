# Анотації типів: що читає FastAPI, а що лише mypy

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python runtime_demo.py          # що FastAPI і Pydantic перевіряють під час запиту; схема OpenAPI
python mypy_only.py             # виконується, хоча код з помилками
mypy --strict mypy_only.py      # ті самі помилки до запуску
python future_gotcha.py         # from __future__ import annotations і модель усередині функції
```

Розбір — сторінка книги «Анотації типів» (Частина II).
