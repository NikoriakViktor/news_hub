# Запуск прикладів: Windows, Linux, macOS

Кожен приклад запускається однаково: віртуальне середовище → залежності → сервер або скрипт. Між системами різняться лише **дві команди**: як створити середовище і як його увімкнути. Після `activate` усе інше (`pip`, `fastapi dev`, `pytest`, `alembic`, `python`) пишеться однаково всюди.

## 1. Python 3.11 або новіший

| Система | Як встановити | Перевірка |
|---|---|---|
| Windows | інсталятор з [python.org](https://www.python.org/downloads/) (разом з ним ставиться лаунчер `py`), або `winget install Python.Python.3.13` | `py --version`; усі встановлені версії — `py -0` |
| macOS | інсталятор з [python.org](https://www.python.org/downloads/) або `brew install python` | `python3 --version` |
| Linux (Ubuntu, Debian) | `sudo apt install python3 python3-venv python3-pip` | `python3 --version` |

Чому 3.11: FastAPI, починаючи з версії 0.162.6, на Python 3.10 не встановлюється — `pip` пише `Requires-Python >=3.11` і `No matching distribution found for fastapi[standard]`.

На macOS і Linux команда — `python3`: просто `python` там часто немає або це старий Python 2. На Windows краще `py`: якщо Python кілька, `python` може виявитись старим (`python --version` покаже), а `py` бере найновіший. Усередині увімкненого середовища `python` є на всіх системах і це саме той Python, з якого створено середовище.

## 2. Середовище і запуск

З папки прикладу (там `requirements.txt`).

**Linux / macOS** (bash, zsh):

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
fastapi dev
```

**Windows** (PowerShell):

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
fastapi dev
```

Середовище увімкнене, якщо на початку рядка терміналу видно `(.venv)`. Вимкнути — `deactivate` (усюди однаково). Сервер працює, поки відкритий термінал; зупинити — `Ctrl+C`. Адреса — http://127.0.0.1:8000/docs.

Наступного разу середовище створювати не треба: лише `cd` у папку і команда `activate`.

## 3. Що пишеться по-різному

| Що | Linux / macOS | Windows (PowerShell) |
|---|---|---|
| створити середовище | `python3 -m venv .venv` | `py -m venv .venv` (конкретна версія: `py -3.13 -m venv .venv`) |
| увімкнути | `source .venv/bin/activate` | `.venv\Scripts\Activate.ps1` |
| змінна для однієї команди | `DATABASE_URL=sqlite:///other.db fastapi dev` | `$env:DATABASE_URL = "sqlite:///other.db"; fastapi dev` |
| прибрати змінну | `unset DATABASE_URL` | `Remove-Item Env:DATABASE_URL` |
| завантажити `.env` у термінал | `set -a; source .env; set +a` | ``Get-Content .env \| Where-Object { $_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=([^#]*)' } \| ForEach-Object { Set-Item "Env:$($Matches[1])" $Matches[2].Trim() }`` |
| скопіювати файл | `cp .env.example .env` | `Copy-Item .env.example .env` |
| видалити файл | `rm notes.db` | `Remove-Item notes.db` |
| хто зайняв порт 8000 | `lsof -i :8000` | `Get-NetTCPConnection -LocalPort 8000` |

Різниця зі змінними: у PowerShell `$env:...` діє до закриття вікна терміналу, а не на одну команду. Тому після досліду прибери змінну (`Remove-Item Env:...`) або відкрий новий термінал.

Рядок з `.env` для PowerShell довгий, бо PowerShell не вміє `source`: він читає файл, бере рядки `ІМ'Я=значення`, відкидає коментарі після `#` і ставить кожну змінну.

Команди для Windows у цьому файлі перевірено в Windows PowerShell 5.1 з Python 3.14: середовище, `Activate.ps1`, `pip install`, `pytest`, `fastapi`, змінні `$env:`, завантаження `.env`.

## 4. Типові проблеми

| Симптом | Система | Що зробити |
|---|---|---|
| `running scripts is disabled on this system` під час `Activate.ps1` | Windows | один раз: `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`, потім знову `.venv\Scripts\Activate.ps1` |
| `No matching distribution found for fastapi[standard]` і `Requires-Python >=3.11` | усі | середовище зі старого Python: видали `.venv` і створи знову з новішого — Windows `py -3.13 -m venv .venv`, Linux `python3.12 -m venv .venv`, macOS `brew install python` |
| `python` відкриває Microsoft Store | Windows | встанови Python з python.org; у «Параметри → Програми → Додаткові параметри → Псевдоніми виконання програм» вимкни `python.exe` і `python3.exe` |
| `ImportError: DLL load failed … An Application Control policy has blocked this file` | Windows | Smart App Control блокує скомпільовані модулі бібліотеки (найчастіше SQLAlchemy): дивись [розділ 9 книги](https://nikoriakviktor.github.io/news_hub/notes_tutorial/09_engine/#result) або запускай у WSL (нижче) |
| `The virtual environment was not created successfully because ensurepip is not available` | Linux | `sudo apt install python3-venv`, потім знову `python3 -m venv .venv` |
| `zsh: no matches found: fastapi[standard]` | macOS (zsh) | квадратні дужки — в лапки: `pip install "fastapi[standard]"`. З `-r requirements.txt` проблеми немає |
| `command not found: python` | macOS, Linux | `python3` (або спершу увімкни середовище) |
| `fastapi: command not found` / `'fastapi' is not recognized` | усі | середовище не увімкнене або залежності не встановлені: `activate`, потім `pip install -r requirements.txt` |
| `curl` у PowerShell 5 питає `Uri:` або друкує `StatusCode`, а не тіло | Windows | у Windows PowerShell 5 `curl` — інша команда (`Invoke-WebRequest`). Пиши `curl.exe` з тими самими аргументами |
| `[Errno 98] Address already in use` / `[WinError 10048]` | усі | порт 8000 зайнятий: `fastapi dev --port 8001` |
| `Could not import module "main"` / `No module named 'notes_app'` | усі | запускай з папки прикладу (де `pyproject.toml`), а не з вкладеної `notes_app` |

## 5. WSL: Linux усередині Windows

Якщо на Windows щось не ставиться або блокується, той самий приклад можна запустити у WSL (Ubuntu). Команди там — як для Linux. Дві відмінності:

- диск `C:` у WSL — це `/mnt/c`: `cd /mnt/c/Users/<твоє_ім'я>/<де_лежить>/news_hub/examples/...`;
- Windows-середовище `.venv` у WSL не працює. Створи окреме в домашній папці (на `/mnt/c` встановлення з WSL у рази повільніше) і вмикай його замість `.venv`:

```bash
python3 -m venv ~/.venvs/news_hub
source ~/.venvs/news_hub/bin/activate
pip install -r requirements.txt
fastapi dev --port 8001
```

Браузер на Windows відкриває такий сервер за адресою http://127.0.0.1:8001/docs.
