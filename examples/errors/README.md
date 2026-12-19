# Формат помилок: `detail` і RFC 9457

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python naive_demo.py     # типові пастки власних обробників
python problem_demo.py   # усі помилки у форматі application/problem+json
```

Розбір — сторінка книги «Формат помилок» (Частина I).
