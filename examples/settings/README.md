# Налаштування: pydantic-settings

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python settings_demo.py   # пріоритет джерел, extra і чужі ключі в .env, SecretStr, помилки при старті, $ у .env
```

Демо створює тимчасову папку з `.env` і `secrets/`, тож нічого у твоїй системі не змінює.
Розбір — сторінка книги «Налаштування: `pydantic-settings`, `.env`, `SecretStr`» (Частина II).
