# Що змінилось у Pydantic 2.14 і SQLAlchemy 2.1.10

**Середовище** (один раз): Linux / macOS — `python3 -m venv .venv`, потім `source .venv/bin/activate`; Windows (PowerShell) — `py -m venv .venv`, потім `.venv\Scripts\Activate.ps1`. Після цього команди нижче однакові на всіх системах; де є відмінність — поруч блок для PowerShell. Python 3.11+, WSL і типові помилки: [Запуск прикладів](../RUNNING.md).

**Linux / macOS:**

```bash
pip install -r requirements.txt
python pydantic_214_demo.py      # зайві ключі в JSON і Python однаково; MISSING; multiple_of=0
python sqlalchemy_2110_demo.py   # #13830: маркер __[POSTCOMPILE_…] у назві → CompileError
DATABASE_URL=postgresql+asyncpg://user:pass@localhost:5432/db python sqlalchemy_2110_demo.py   # + класи помилок asyncpg
```

**Windows** (PowerShell):

```powershell
pip install -r requirements.txt
python pydantic_214_demo.py      # зайві ключі в JSON і Python однаково; MISSING; multiple_of=0
python sqlalchemy_2110_demo.py   # #13830: маркер __[POSTCOMPILE_…] у назві → CompileError
$env:DATABASE_URL = "postgresql+asyncpg://user:pass@localhost:5432/db"; python sqlalchemy_2110_demo.py   # + класи помилок asyncpg
```

Перевірено 2026-12-09: Pydantic 2.14.4, SQLAlchemy 2.1.10, PostgreSQL 16, Python 3.13. Вивід на старих версіях
(Pydantic 2.13.5, SQLAlchemy 2.1.8) для порівняння — на сторінці [Що нового у версіях](../../docs/reference/whats_new.md).
