# django_mw: ті самі middleware і кеш у Django

Для порівняння з `mw_01_middleware` і `mw_03_redis_cache`: нотатки в пам'яті, три middleware-класи, кеш списку.

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver 8001   # → http://127.0.0.1:8001/notes
python manage.py test notes       # тести
REDIS_URL=redis://localhost:6379/0 python manage.py runserver 8001   # кеш у справжньому Redis
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python manage.py runserver 8001   # → http://127.0.0.1:8001/notes
python manage.py test notes       # тести
$env:REDIS_URL = "redis://localhost:6379/0"; python manage.py runserver 8001   # кеш у справжньому Redis
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/12_middleware/).
