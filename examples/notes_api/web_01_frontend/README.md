# web_01_frontend: Сторінка нотаток у браузері: `app.frontend()`

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head                                  # база notes.db з нотатками olena і taras (пароль Sup3r-secret!)
fastapi dev                                           # сторінка → http://127.0.0.1:8000/, документація → /docs
fastapi dev --host 0.0.0.0                            # відкрити з іншого комп'ютера: http://<адреса цього комп'ютера>:8000/
pytest -q                                             # тести кроку
pytest --cov -q                                       # + покриття (.coveragerc)
docker compose up -d redis
REDIS_URL=redis://localhost:6390/15 pytest --cov -q   # на справжньому Redis
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
alembic upgrade head                        # база notes.db з нотатками olena і taras (пароль Sup3r-secret!)
fastapi dev                                 # сторінка → http://127.0.0.1:8000/, документація → /docs
fastapi dev --host 0.0.0.0                  # відкрити з іншого комп'ютера: http://<адреса цього комп'ютера>:8000/
pytest -q                                   # тести кроку
pytest --cov -q                             # + покриття (.coveragerc)
docker compose up -d redis
$env:REDIS_URL = "redis://localhost:6390/15"; pytest --cov -q   # на справжньому Redis
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

`dist/` — це `index.html` і один `assets/app.js` без збирання: зміни файл і онови сторінку в браузері.

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/20_frontend/).
