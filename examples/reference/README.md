# Перевірка шпаргалок «Довідника»

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python cheatsheet_check.py
```

Кожен фрагмент сторінок «Шпаргалка FastAPI» і «Шпаргалка Pydantic» запускається тут через `TestClient`;
вивід скрипта наведено на цих сторінках.
