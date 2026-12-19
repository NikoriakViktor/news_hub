# test_03_coverage: Покриття

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi dev         # → http://127.0.0.1:8000/docs
pytest -q           # тести кроку
pytest -m unit -q   # лише швидкі тести
pytest --cov -q     # + покриття (.coveragerc)
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
fastapi dev         # → http://127.0.0.1:8000/docs
pytest -q           # тести кроку
pytest -m unit -q   # лише швидкі тести
pytest --cov -q     # + покриття (.coveragerc)
```

Python 3.11+, WSL, типові помилки («running scripts is disabled», зайнятий порт, Windows блокує бібліотеку): [Запуск прикладів](../../RUNNING.md).

Розбір — у книзі: [Zero to Hero: нотатки](https://nikoriak.dev/news_hub/notes_tutorial/17_testing/).
