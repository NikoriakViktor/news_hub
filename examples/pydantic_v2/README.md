# Моделі Pydantic 2

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

```bash
pip install -r requirements.txt
python models_demo.py       # Field, model_validate, model_dump(mode=...), exclude_unset і PATCH
python strict_demo.py       # lax і strict: що перетворюється, чотири способи strict, strict у FastAPI
python validators_demo.py   # field_validator before/after, model_validator, computed_field, типові помилки
python types_demo.py        # HttpUrl, AnyUrl, EmailStr, AwareDatetime; HttpUrl і SQLite
python validation_error_demo.py  # type/loc/msg/input/ctx, переклад повідомлень, ValidationError у маршруті → 500
python config_demo.py      # ConfigDict: extra і масове присвоєння, frozen, from_attributes і async SQLAlchemy
python migration_demo.py    # той самий код; запусти ще раз після pip install "pydantic<2" — побачиш різницю з Pydantic 1
```

Розбір — сторінка книги «Моделі Pydantic 2» (Частина II).
