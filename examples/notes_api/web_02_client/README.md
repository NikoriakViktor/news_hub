# web_02_client: Контракт API і згенерований клієнт TypeScript

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
alembic upgrade head                                  # база notes.db з нотатками olena і taras (пароль Sup3r-secret!)
fastapi dev                                           # сторінка → http://127.0.0.1:8000/, документація → /docs
python export_openapi.py                              # після зміни API: записати контракт openapi.json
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
python export_openapi.py                    # після зміни API: записати контракт openapi.json
pytest -q                                   # тести кроку
pytest --cov -q                             # + покриття (.coveragerc)
docker compose up -d redis
$env:REDIS_URL = "redis://localhost:6390/15"; pytest --cov -q   # на справжньому Redis
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Сторінку зібрано заздалегідь (`dist/assets/app.js` лежить у git), тож для запуску й тестів Node не потрібен. Щоб змінити
сторінку або клієнт, потрібен Node 22.18 або новіший:

```bash
cd frontend
npm install                                           # один раз
npm run client                                        # ../openapi.json → src/client
npm run build                                         # перевірити типи і зібрати ../dist/assets/app.js
```

Без Node на комп'ютері — те саме в контейнері, з папки кроку (Linux, macOS, WSL):

```bash
docker run --rm -u "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/work" -w /work/frontend node:22-slim \
  sh -c "npm install && npm run client && npm run build"
```

Файли в `frontend/src/client/` руками не правимо: їх перезаписує `npm run client`.

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/21_client/).
