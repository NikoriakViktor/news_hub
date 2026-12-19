# db_04_alembic: Міграції Alembic

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head   # спершу: таблиці (як migrate у Django)
fastapi dev            # → http://127.0.0.1:8000/docs
pytest -q              # тести кроку
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head   # спершу: таблиці (як migrate у Django)
fastapi dev            # → http://127.0.0.1:8000/docs
pytest -q              # тести кроку
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/11_migrations/).
