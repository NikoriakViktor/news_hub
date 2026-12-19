# llm_02_prompt_variants: Промпт-інжиніринг: сім варіантів і eval

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi dev                                           # → http://127.0.0.1:8000/docs
pytest -q                                             # тести кроку
pytest --cov -q                                       # + покриття (.coveragerc)
python -m evals.report                                # таблиця зі справжніх відповідей Claude (без ключа)
cp .env.example .env                                  # ключ Claude: ANTHROPIC_API_KEY (або `ant auth login`)
set -a; source .env; set +a; LLM_PROVIDER=claude fastapi dev   # справжня модель
docker compose up -d redis
REDIS_URL=redis://localhost:6390/15 pytest --cov -q   # на справжньому Redis
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
fastapi dev                                 # → http://127.0.0.1:8000/docs
pytest -q                                   # тести кроку
pytest --cov -q                             # + покриття (.coveragerc)
python -m evals.report                      # таблиця зі справжніх відповідей Claude (без ключа)
Copy-Item .env.example .env                 # ключ Claude: ANTHROPIC_API_KEY (або `ant auth login`)
Get-Content .env | Where-Object { $_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=([^#]*)' } | ForEach-Object { Set-Item "Env:$($Matches[1])" $Matches[2].Trim() }   # змінні з .env
$env:LLM_PROVIDER = "claude"; fastapi dev   # справжня модель
docker compose up -d redis
$env:REDIS_URL = "redis://localhost:6390/15"; pytest --cov -q   # на справжньому Redis
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/19_llm/).
