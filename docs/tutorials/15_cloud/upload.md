---
title: "fastapi deploy: які файли поїдуть і як їх виключити"
description: "Як до деплою побачити список файлів, які забере fastapi deploy, сховати базу й бекапи через .fastapicloudignore і описати залежності в pyproject.toml."
---

# fastapi deploy: які файли поїдуть і як їх виключити

**Коротко.** Команда `fastapi deploy` пакує всю папку проєкту, крім `.env`, `.venv` і `.git`. Файл SQLite і резервні копії вона може забрати, а `.gitignore` без репозиторію не діє. Створи `.fastapicloudignore` з рядками `*.db` і `backups/`, а версію Python і залежності запиши в `pyproject.toml`.

> **Навіщо ця сторінка.** Ти побачиш повний список файлів, які забере `fastapi deploy`, **до** того, як її запустити, і прибереш із нього чуже листування.

## Одна команда, чотири дії { #four }

За документацією, `fastapi deploy` робить чотири речі: пакує й вивантажує файли, ставить залежності, запускає нову версію й перевіряє, що вона жива. Якщо нова не піднялася, лишається попередня.

Перша дія відбувається на твоєму комп'ютері. Тож її можна роздивитися без облікового запису.

??? question "Подумай: у папці проєкту Дмитра лежать код, тести, `.env`, `news_hub.db` і `backups/`. Що з цього поїде?"
    Перше, що спадає на думку: «усе, крім того, що в `.gitignore`». Це майже правда, і в слові «майже» сьогодні вся сторінка.

## Подивитися, не відправляючи { #look }

Команда `fastapi` встановлена в тебе, і функція, яка вибирає файли, теж. Дмитро викликає лише її:

```python
from collections import Counter
from pathlib import Path

from fastapi_cloud_cli.commands.deploy.archive import _rignore_walk

root = Path(".").resolve()
files = [path.relative_to(root) for path in _rignore_walk(root) if path.is_file()]
print(len(files), "файлів")
for name, count in Counter(path.parts[0] for path in files).most_common():
    print(count, name)
```

!!! note "Підкреслення на початку назви"
    `_rignore_walk` — внутрішня функція. У новій версії вона може зникнути, тож у застосунку на неї не спираються. Для цікавості й для тесту — можна.

Проєкт Дмитро скопіював на ноутбук архівом, без папки `.git`. Ось що вийшло:

```text
156 файлів
64 tests
46 news_hub
12 migrations
7 examples
5 scripts
3 .claude
1 news_hub.db
…
1 backups
…
```

Дмитро перечитує два рядки. `news_hub.db` — це підписки, теми й налаштування живих людей. `backups` — те саме за минулі тижні. Ще одна команда, і воно лежало б у чужому сховищі.

А де ж `.env`? Його немає. Файли `.env` і `.env.*`, як і `.venv` та `.git`, команда не бере ніколи: це записано в ній самій. Про твою базу вона не знає нічого.

??? question "Подумай: `backups/` записано в `.gitignore`. Чому вони в списку?"
    Бо `.gitignore` діє, коли папка — репозиторій git. Тут `.git` немає, і правила мовчать. З репозиторієм `backups/` зникає зі списку, і файлів стає 155. А `news_hub.db` лишається й тоді: у `.gitignore` цього кроку його не було.

## Виправлення: список того, що лишається вдома { #ignore }

Для цього є окремий файл — `.fastapicloudignore`. Пишуть його так само, як `.gitignore`, але діє він завжди й має перевагу:

```text
# дані: файл SQLite і резервні копії — це листування людей, а не код
*.db
*.sqlite3
*.rdb
backups/

# розробка
tests/
examples/
…
```

Той самий список після цього:

```text
62 файлів
46 news_hub
12 migrations
1 alembic.ini
1 uv.lock
1 pyproject.toml
1 data
```

Було 156 файлів, стало 62, і тепер у списку лише те, без чого застосунок не працює. З папкою `.git` чи без неї результат однаковий.

Щоб за пів року ніхто не зіпсував цього випадково, список стереже тест `test_data_and_backups_stay_at_home`. Він кладе в порожню папку базу, копію й `.env` і питає ту саму функцію, що поїде.

!!! danger "Забув раніше — вважай, що дані вже не вдома"
    Якщо база хоч раз поїхала, правило в `.fastapicloudignore` її не поверне. Паролі й токени з такого файлу міняють, а не ховають.

## Список продуктів { #dependencies }

На власному сервері залежності ставив Dockerfile. Тут його немає: хмара читає `pyproject.toml` і файл точних версій `uv.lock`.

```toml
[project]
name = "news-hub"
version = "0.15.0"
requires-python = "==3.12.*"
dependencies = [
    "pydantic>=2.14",
    "fastapi[standard]>=0.166",
    # … решта — ті самі, що в requirements.txt
]

[tool.fastapi]
entrypoint = "news_hub.api:app"
```

Три рядки тут важливіші, ніж здається.

- **`requires-python`.** Без нього хмара візьме найновіший Python. News Hub перевірено на 3.12, у Dockerfile теж 3.12.
- **`fastapi[standard]`.** Команда `fastapi` приходить саме з ним. У списку для Docker лишається `fastapi[opentelemetry]`: там працює uvicorn напряму.
- **`entrypoint`.** Застосунок лежить не в `main.py`, і без підказки його довелося б називати щоразу. Перевірка проста: якщо `fastapi dev` стартує без аргументів, стартує й хмара.

Тепер залежності записані двічі, а два списки рано чи пізно розходяться. Дмитро перевірив, що дав би `uv lock` без догляду: FastAPI 0.168.4 у хмарі проти 0.166.0 в образі Docker, і ще два десятки таких пар. Помилку, яка є лише в одному з двох місць, шукати найважче. Тому версії вирівняно, і тест `test_cloud_and_docker_run_the_same_versions` звіряє обидва файли.

## Генеральна репетиція { #rehearsal }

Чи вистачить 62 файлів? Дмитро розпаковує архів в окрему папку, і з неї збирає образ:

```dockerfile
FROM python:3.12-slim
RUN pip install -q uv
WORKDIR /app
COPY app/pyproject.toml app/uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY app ./
CMD ["uv", "run", "--no-sync", "fastapi", "run", "--port", "8000"]
```

Образ зібрався, `/health` відповідає. Отже, у список потрапило все потрібне. Це не доводить, що хмара зробить так само, зате половину причин для червоного розгортання вже відкинуто.

## Перевір себе { #self-check }

1. Чому список файлів варто дивитися до розгортання, а не після?
2. Чим `.fastapicloudignore` надійніший за `.gitignore`?
3. Навіщо звіряти версії в `uv.lock` і `requirements.lock`?

??? success "Відповіді"

    1. Вивантажені дані вже не вдома, і назад їх не забереш.
    2. Він діє і без репозиторію git, має перевагу, і в нього можна записати те, що в git лежить, а в хмарі зайве.
    3. Інакше помилка з'являється лише в одному з двох місць, і в коді причини не видно.

Далі — [Cold start Python: чому застосунок у хмарі засинає](sleep.md).

**Офіційна документація:** [Ignore or Un-ignore Files](https://fastapicloud.com/docs/builds-and-deployments/fastapicloudignore/) — правила `.fastapicloudignore`; [Install Dependencies](https://fastapicloud.com/docs/builds-and-deployments/install-dependencies/) — `pyproject.toml`, `uv.lock`, версія Python.
