---
title: "FastAPI і uv: pyproject.toml, uv.lock і запуск проєкту"
description: "Як створити й запустити проєкт FastAPI через uv: uv init, uv add, uv run fastapi dev. Навіщо pyproject.toml, uv.lock і .python-version, з прикладом."
---

# FastAPI і uv: pyproject.toml, uv.lock і запуск проєкту { #uv }

**Коротко.** Створи проєкт командою `uv init --bare`, додай FastAPI через `uv add "fastapi[standard]"` і запусти сервер командою `uv run fastapi dev`. Потрібні бібліотеки записано в `pyproject.toml`, точні версії – в `uv.lock`, а середовище `.venv` uv створює сам. Саме так радить починати офіційна документація FastAPI.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 7+ (частина 1, після проєкту з файлів) · [← 7. Проєкт з кількох файлів](07_project.md) · [8. SQLite: дані в базі →](08_raw_sql.md)
> Код: [`examples/notes_api/api_13_uv`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_13_uv) — [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/pyproject.toml), [`uv.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/uv.lock), [`.python-version`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/.python-version).

> **Що ти винесеш з цього розділу.** Код нотаток не зміниться жодним рядком. Зміниться те, як проєкт переїжджає на інший комп'ютер. Ти опишеш його в `pyproject.toml`, зафіксуєш точні версії в `uv.lock`, закріпиш версію Python і запустиш усе однією командою, без `activate`. А ще побачиш, що стається, коли список бібліотек і lock розходяться, і що `uv` за тебе не зробить.

## Де ми зараз { #where }

Після [розділу 7](07_project.md) у Дмитра пакет `notes_app/`, `requirements.txt` на три рядки і `pyproject.toml`, у якому є лише `entrypoint`. На його ноутбуці все працює: середовище він створив ще в розділі 1 і відтоді просто вмикає.

## Історія: «У мене не запускається» { #story }

Тарас нарешті має доступ до репозиторію. Він клонує проєкт, заходить у папку і пише те, що бачив у Дмитра на екрані:

```text
$ fastapi dev
bash: fastapi: command not found
```

— Середовище створи, — відповідає Дмитро. — Потім увімкни, постав залежності й запускай.

— Яке середовище? Де це написано?

За пів години Тарас збирає все з повідомлень у чаті. Сервер працює, але списки версій у них різні. І Дмитро бачить одразу три болі:

1. **Запуск живе в чаті, а не в проєкті.** Чотири команди, порядок важливий, а у Windows дві з них інші.
2. **Однаковий `requirements.txt` дає різні бібліотеки.** `fastapi[standard]>=0.167` означає «ця або новіша», тож результат залежить від дня встановлення.
3. **Незрозуміло, що в середовищі своє, а що приїхало разом із ним.** Бібліотеку прибрали, а її супутники лишились.

Другий біль легко виміряти. Беремо той самий `requirements.txt` кроку 12 і питаємо, що встановилося б 11 грудня 2026 року і що 27 грудня. Ось п'ять рядків з різниці:

```text
$ diff versions_2026-12-11.txt versions_2026-12-27.txt
< fastapi==0.168.0
< python-multipart==0.0.34
< starlette==1.10.0
< typer==0.29.3
< uvicorn==0.56.0
---
> fastapi==0.169.0
> python-multipart==0.0.37
> starlette==1.11.2
> typer==0.30.1
> uvicorn==0.58.0
```

За шістнадцять днів змінилися 23 бібліотеки з 63. У файлі Дмитра не змінилося нічого.

??? question "Подумай: що з цього небезпечніше — сервер, який не запустився, чи сервер, який запустився з іншими версіями?"
    Другий. Перший видно одразу: `command not found`, і ти йдеш шукати причину. Другий мовчить. Помилка, яка є лише в Тараса, буде виглядати як помилка в його застосунку, і шукати її почнуть не там.

## Перша спроба: `pip freeze` { #freeze }

Дмитро знає цей рецепт із Django: записати все, що стоїть у середовищі.

```bash
pip freeze > requirements.txt
```

Другий біль зник: версії тепер точні. Але у файлі замість трьох рядків 63. Серед них `annotated-doc`, `h11`, `rignore`. Дмитро їх не вибирав і не знає, чи можна їх прибрати.

Третій біль справжній, і `pip` його не лікує. У чистому середовищі, де поставили лише `fastapi[standard]`, 60 пакетів разом із самим `pip`. Після видалення:

```text
$ pip uninstall -y fastapi
  Successfully uninstalled fastapi-0.169.0
$ pip list
… 59 пакетів
```

FastAPI пішов, а всі, кого він привів, лишились.

??? question "Подумай: `requirements.txt` з трьох рядків і файл із 63 рядків відповідають на різні запитання. На які?"
    Три рядки кажуть, **чого я хочу**: FastAPI, клієнт для тестів, pytest. 63 рядки кажуть, **що саме я отримав** одного дня. Обидві відповіді потрібні: першу пише людина, другу — програма. Біда починається, коли їх намагаються втиснути в один файл.

## Ідея: список покупок і чек { #idea }

Мама Дмитра, Олена, пише в нотатках: «Купити молоко». Це **список покупок**: коротко, лише те, що потрібно. Після магазину в неї є **чек**: яке саме молоко, скільки коштує, і ще пакет, про який вона не думала. За списком двоє людей принесуть різне молоко. За чеком — однакове.

| У житті | У проєкті | Хто пише | У git |
|---|---|---|---|
| список покупок | `pyproject.toml` | ти, або `uv add` за тебе | так |
| чек | `uv.lock` | лише `uv` | так |
| холодильник | `.venv/` | `uv` за чеком | ні |

Холодильник не возять із собою. Його наповнюють наново за чеком, і це дешево.

## Теорія { #theory }

[`uv`](https://docs.astral.sh/uv/) — одна програма замість кількох: ставить бібліотеки (як `pip`), створює середовища (як `venv`), веде lock-файл і завантажує сам Python, якщо потрібного немає. Її встановлюють один раз на комп'ютер, а не в кожен проєкт:

=== "Linux / macOS"

    ```bash
    curl -LsSf https://astral.sh/uv/install.sh | sh
    ```

=== "Windows (PowerShell)"

    ```powershell
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
    ```

Інші способи, зокрема Homebrew і winget, є в [інструкції з установлення](https://docs.astral.sh/uv/getting-started/installation/). Далі команди однакові на всіх системах.

### Новий проєкт: чотири команди { #new }

Так починає [туторіал FastAPI](https://fastapi.tiangolo.com/uk/tutorial/), і так почав би Дмитро, якби робив нотатки сьогодні:

```bash
uv init notes-api --bare
cd notes-api
uv add "fastapi[standard]"
uv run fastapi dev
```

`--bare` створює лише `pyproject.toml`, без зразків коду. Для останньої команди в папці вже має бути `main.py` із розділу 1.

### Навіщо `uv run` { #run }

`uv run <команда>` перед запуском робить три речі: перевіряє, що `uv.lock` відповідає `pyproject.toml`, доводить `.venv` до стану з lock і аж тоді виконує команду всередині цього середовища. Тому `activate` не потрібен, і забути його неможливо.

| Було | Стало |
|---|---|
| `python3 -m venv .venv`, `activate`, `pip install -r requirements.txt`, `fastapi dev` | `uv run fastapi dev` |
| `pytest -q` в увімкненому середовищі | `uv run pytest -q` |
| `pip install X` і дописати в `requirements.txt` | `uv add X` |
| `pip uninstall X`, а супутники лишаються | `uv remove X` |

### Бібліотеки для роботи і для розробки { #dev }

Серверу потрібен FastAPI. `pytest` потрібен Дмитрові, а не користувачам. Тому тестові бібліотеки додають окремою групою:

```bash
uv add --dev pytest httpx2
```

На ноутбуці стоять обидві групи. На сервері команда `uv sync --no-dev` лишить тільки першу.

## Зміна в коді { #change }

Дмитро не починає з нуля: папка `notes_app/` уже є. Він пробує додати FastAPI і одразу отримує відмову:

```text
$ uv add "fastapi[standard]"
error: Project is missing a `[project]` table; add a `[project]` table to use production dependencies, or run `uv add --dev` instead
$ uv init --bare
error: Project is already initialized in `…/api_12_project` (`pyproject.toml` file exists)
```

Файл `pyproject.toml` є, але в ньому лише адреса застосунку для `fastapi dev`. Хто цей проєкт і що йому потрібно, там не сказано. Дмитро дописує таблицю `[project]` вгорі файлу:

```toml
[project]
name = "notes-api"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = []
```

І віддає решту `uv`:

```bash
uv python pin 3.12
uv add "fastapi[standard]"
uv add --dev pytest httpx2
```

Ось увесь [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_13_uv/pyproject.toml) після цього:

```toml
[project]
name = "notes-api"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    "fastapi[standard]>=0.169.0",
]

[tool.fastapi]
# `fastapi dev` / `fastapi run` беруть застосунок звідси
entrypoint = "notes_app.main:app"

[dependency-groups]
dev = [
    "httpx2>=2.18.2",
    "pytest>=9.2.0",
]
```

| Таблиця | На що відповідає | Хто читає |
|---|---|---|
| `[project]` | як звати проєкт, який Python і які бібліотеки потрібні | `uv`, `pip`, FastAPI Cloud |
| `[tool.fastapi]` | де лежить `app` | `fastapi dev`, `fastapi run`, `fastapi deploy` |
| `[dependency-groups]` | що потрібно лише розробнику | `uv` |

Три рядки людини і 66 записів у `uv.lock`. Lock відкривати корисно, а правити руками не можна:

```toml
[[package]]
name = "fastapi"
version = "0.169.0"
source = { registry = "https://pypi.org/simple" }
```

Поруч із кожною версією там записано і хеш файлу. Якщо пакет на сервері підмінять, хеш не збіжиться, і встановлення зупиниться.

`requirements.txt` Дмитро видаляє. Два списки в одному проєкті рано чи пізно розійдуться.

### Пастка: `requires-python` не вибирає Python { #python-version }

Спершу Дмитро не писав `uv python pin`. У Тараса той самий проєкт відповів так:

```text
$ uv run fastapi dev
Using CPython 3.15.1
Creating virtual environment at: .venv
```

У Дмитра 3.12, у Тараса 3.15. Помилки немає: `>=3.12` — це **нижня межа**, і 3.15 їй відповідає. Точну версію тримає окремий файл `.python-version`, який і створює `uv python pin 3.12`. Він теж іде в git.

А якщо попросити старіший Python, межа спрацює:

```text
$ uv run -p 3.11 python -V
Using CPython 3.11.17
error: The requested interpreter resolved to Python 3.11.17, which is incompatible with the project's Python requirement: `>=3.12` (from `project.requires-python`)
```

## Результат { #result }

Тарас видаляє стару папку, клонує проєкт знову й пише одну команду. Ось що було в консолі 27 грудня 2026 року:

```text
$ uv run fastapi dev
Using CPython 3.12.3 interpreter at: /usr/bin/python3.12
Creating virtual environment at: .venv
Installed 63 packages in 54ms

 ⚡️ Starting FastAPI in development mode
 🐍 Using import string: notes_app.main:app
 🌐 Server started at http://127.0.0.1:8000
    Documentation at http://127.0.0.1:8000/docs
```

Без активації, без чату, з тими самими 63 версіями, що й у Дмитра. Тести йдуть так само:

```text
$ uv run pytest -q
...                                                                      [100%]
3 passed in 1.05s
```

54 мілісекунди тут тому, що бібліотеки вже лежали в кеші `uv` на цьому комп'ютері. Чесне порівняння — однаковий `requirements.txt` кроку 12, нове порожнє середовище, один запуск на одному ноутбуці:

| | `pip install` | `uv pip install` |
|---|---|---|
| перше встановлення, без кешу | 37,4 с | 3,5 с |
| бібліотеки вже в кеші | 10,9 с | 0,2 с |

У тебе числа будуть інші: вони залежать від мережі й диска. Важливий наслідок: `.venv` більше не шкода. Зламалося — видали папку і виконай `uv sync`.

## Зламай навмисно: список змінився, а чек ні { #locked }

Дмитро дописує `"sqlalchemy>=2.0"` у `dependencies` руками й забуває про lock. На ноутбуці `uv run` мовчки оновить `uv.lock`. А на сервері й у CI мовчати не можна, тому там просять перевірити:

```text
$ uv sync --locked
error: The lockfile at `uv.lock` needs to be updated, but `--locked` was provided.

hint: To update the lockfile, run `uv lock`.
```

Команда завершується з кодом 1, і збірка зупиняється. Саме так цей крок перевіряється в GitHub Actions цієї книги:

```yaml
- uses: astral-sh/setup-uv@v6
- run: uv sync --locked
- run: uv run pytest -q
```

### Оновити одну бібліотеку { #upgrade }

Lock тримає версії, доки ти сам не попросиш інші. Уяви, що в ньому стоїть FastAPI 0.167.0:

```text
$ uv lock --upgrade-package fastapi
Resolved 66 packages in 193ms
Updated fastapi v0.167.0 -> v0.169.0
```

Одна команда, один рядок у звіті, а в git видно, що саме змінилось. Далі `uv run pytest -q`, і якщо зелено — коміт. Оновити все одразу: `uv lock --upgrade`.

### Якщо комусь потрібен `requirements.txt` { #export }

Деякі сервіси й [Dockerfile з `pip`](https://fastapi.tiangolo.com/deployment/docker/) чекають старий файл. Його не ведуть руками, а отримують із lock:

```bash
uv export --format requirements-txt --no-dev --no-emit-project --output-file requirements.txt
```

## Решта кроків книги { #other-steps }

У папках інших кроків лежить `requirements.txt`: так їх можна запустити і без `uv`. З `uv` теж легко, без `venv` та `activate`:

```bash
uv run --with-requirements requirements.txt fastapi dev
```

Ця команда створить у папці порожні для кроку `.venv` і `uv.lock`: у git вони не потрібні.

## Правило { #rule }

> **Чого хочу — у `pyproject.toml`, що отримав — у `uv.lock`, обидва в git, `.venv` — ніколи.** Бібліотеки додавай через `uv add`, запускай через `uv run`. Версію Python закріпи через `uv python pin`. На сервері та в CI — `uv sync --locked`.

## Як це в Django { #django }

Django тут нічого не диктує: `uv` однаково працює для обох.

| Що | Django-проєкт Дмитра | FastAPI з `uv` |
|---|---|---|
| список бібліотек | `requirements.txt` | `pyproject.toml` |
| точні версії | `pip freeze` | `uv.lock` |
| запуск сервера | `activate`, `python manage.py runserver` | `uv run fastapi dev` |
| те саме з `uv` | `uv run python manage.py runserver` | `uv run fastapi dev` |
| де записано, що запускати | `manage.py`, `settings.py` | `[tool.fastapi] entrypoint` |

## Що `uv` не вирішує { #limits }

- **Чи сумісна нова версія з твоїм кодом.** `uv` підбирає версії, які погоджуються між собою. Чи працюють із ними нотатки, скажуть лише [тести](17_testing.md).
- **Сервіси поза Python.** PostgreSQL і Redis у `pyproject.toml` не запишеш. Для них є [Docker](../10_docker_and_ci/README.md).
- **Паролі й ключі.** Їм не місце ні в `pyproject.toml`, ні в lock: для них є [змінні середовища](../02_typing_and_pydantic/settings.md).
- **Кого пускати в проєкт.** Хеш доводить, що файл той самий, але не доводить, що бібліотека добра. Перш ніж писати `uv add`, подивись, що це за пакет і чи правильно написана назва.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/api_12_project examples/notes_api/api_13_uv
```

- `notes_app/` і тести — без змін;
- `requirements.txt` → таблиці `[project]` і `[dependency-groups]` у `pyproject.toml`;
- нові файли `uv.lock` і `.python-version`.

## Перевір себе { #check }

??? question "1. Тарас видалив `uv.lock`, бо «він завеликий», і виконав `uv run fastapi dev`. Що станеться?"
    Сервер запуститься. `uv` створить новий lock із найновішими версіями, дозволеними в `pyproject.toml`. Тобто повернеться другий біль: у Тараса знову інші бібліотеки, ніж у Дмитра.

??? question "2. Чому `.venv` не кладуть у git, а `uv.lock` кладуть?"
    `.venv` — тисячі файлів, зібраних під одну систему й один Python: із Linux на Windows вони не переїдуть. `uv.lock` — текст, за яким те саме середовище збирається на будь-якій системі.

??? question "3. `pytest` записали в `dependencies` замість групи `dev`. Що зламається?"
    Нічого. Просто `uv sync --no-dev` на сервері теж його поставить: більше пакетів, більший образ, більше коду, який треба оновлювати.

??? question "4. У чистому проєкті з одним FastAPI `uv remove fastapi` прибрав усі 59 пакетів, а `pip uninstall` — один. Звідки `uv` знає, що решта зайва?"
    Після видалення він перерахував lock з того, що лишилося в `pyproject.toml`. Пакети, які нікому зі списку більше не потрібні, у новий lock не потрапили, і `.venv` привели до нього. `pip` не пам'ятає, що ти просив сам, а що приїхало разом із цим.

## Що далі: нотатки однаково зникають { #next }

**Точка росту.** Тепер у Дмитра й Тараса той самий код, той самий Python і ті самі бібліотеки. Тарас створює в себе нотатку, перезапускає сервер, і вона зникає. «Значить, справа не в моєму комп'ютері», — каже він. І це вперше можна стверджувати напевно.

Нотатки досі живуть у словнику в пам'яті процесу. У [розділі 8](08_raw_sql.md) вони переїдуть у файл бази SQLite.

**Офіційна документація:**

- [Туторіал FastAPI: встановлення](https://fastapi.tiangolo.com/uk/tutorial/) — `uv init`, `uv add`, `uv run fastapi dev`.
- [Віртуальні середовища у FastAPI](https://fastapi.tiangolo.com/uk/virtual-environments/) — чому автор FastAPI радить `uv`.
- [uv і FastAPI](https://docs.astral.sh/uv/guides/integration/fastapi/) — як перевести наявний проєкт і зібрати Docker-образ.
- [Проєкти в uv](https://docs.astral.sh/uv/guides/projects/) — `pyproject.toml`, `uv.lock`, `.python-version`.
- [Lock і синхронізація](https://docs.astral.sh/uv/concepts/projects/sync/) — `--locked`, `--upgrade-package`.
- [Як писати pyproject.toml](https://packaging.python.org/en/latest/guides/writing-pyproject-toml/) — усі поля таблиці `[project]`.
