---
title: "GitHub Actions не запускається: on, branches і paths"
description: "Коли запускається workflow у GitHub Actions: pull_request і push, що означає branches, фільтр paths, concurrency для старих запусків і перевірка скриптом."
---

# GitHub Actions не запускається: on, branches і paths

**Коротко.** Коли запускати workflow, каже розділ `on`. Якщо він не стартує на PR, перевір фільтри: `branches` означає гілку, **у яку** зливають, а `paths` пропускає запуск, коли змінені файли не підходять. Щоб новий push скасовував попередній запуск, додай `concurrency`.

> Крок 12 · розділ 1 з 4. Код: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) — блоки `on`, `concurrency`, `env`, `defaults`.
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md). Приклади для запуску: [`examples/ci_cd/ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py), [`examples/ci_cd/triggers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/triggers.py).

> **Що ти винесеш з цього розділу.** Ти спершу запустиш перевірки «руками» простим Python і побачиш, що саме автоматизує CI. Потім розбереш, з чого складається workflow GitHub Actions, і налаштуєш, **коли** він запускається: на кожен PR, що стосується проєкту, у будь-яку гілку, без зайвих повторів і без застарілих прогонів. І ти перевіриш тригери не на слово, а скриптом, що читає самі YAML-файли.

## Задача { #task }

У проєкті 609 тестів, `mypy --strict`, тести образу й smoke стеку. Ти змінюєш одну функцію в парсері, «це ж дрібниця», робиш push — і не запускаєш нічого. Колега зливає твій PR, бо «там одна строчка». Наступного ранку стрічка News Hub показує посилання, що ведуть у нікуди.

Потрібен автомат, який запускає перевірки сам. І першим питанням для нього буде не «що перевіряти», а **«коли»**:

- на **кожен** PR, що змінює `steps/12_ci_cd`, — у яку б гілку цей PR не націлювали;
- не запускатися, коли змінились лише книга чи інший крок;
- кожен коміт перевіряти **один** раз, а застарілий прогін не тримати на раннері, коли в PR уже новий коміт.

??? question "Подумай: що гірше — PR з червоним хрестиком CI чи PR, де перевірки CI немає зовсім?"
    Другий. Червоний хрестик видно — його виправлять, і злити такий PR важко. Відсутню перевірку не видно: у PR немає ні галочки, ні хрестика, а сторінка виглядає як «усе гаразд». Такий PR зливають, і ніхто не помічає, що CI не запускався. Далі в цьому розділі ти побачиш, як легко отримати таку тишу одним рядком у тригерах.

## Ідея: контроль на кожному виході на посадку { #idea }

Уяви аеропорт. Контроль безпеки має бути на **кожному** шляху до літака. Якщо його поставили лише біля виходу А, пасажири виходу Б сідають у літак без перевірки. І ніхто цього не помітить: проблем не видно, бо їх ніхто не шукає.

У GitHub Actions:

- **подія** (`on`) — «пасажир іде на посадку»: PR, push, ручний запуск;
- **фільтри** (`branches`, `paths`) — «на яких виходах стоїть контроль»;
- **workflow** — сам контроль: набір перевірок, однаковий для всіх;
- **`concurrency`** — «пасажир передумав і став у чергу знову — стару перевірку скасувати».

## Спершу — CI руками { #plain-python }

Що робить CI, коли запускається? Те саме, що ти можеш зробити сам: по черзі запустити перевірки з папки проєкту і зупинитися на першій, що впала. Скрипт [`ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py) — це «один job» на стандартній бібліотеці:

```python title="examples/ci_cd/ci_by_hand.py (головне)"
CHECKS = [
    ("швидкі тести", [sys.executable, "-m", "pytest", "-m", "unit", "-q", "-p", "no:cacheprovider"]),
    ("усі тести", [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"]),
    ("типи", [sys.executable, "-m", "mypy", "--strict", "--no-incremental", "news_hub"]),
]
...
for name, cmd in CHECKS:
    done = subprocess.run(cmd, cwd=step, capture_output=True, text=True, check=False)
    ...
    if done.returncode != 0:
        print("зупинка: наступні перевірки не запускались")
        sys.exit(done.returncode)
print("усе зелене")
```

```text
$ python examples/ci_cd/ci_by_hand.py steps/12_ci_cd
✓ швидкі тести  код 0    7.1 с  321 passed, 296 deselected in 4.37s
✓ усі тести     код 0   46.2 с  609 passed, 8 deselected in 42.75s
✓ типи          код 0   14.1 с  Success: no issues found in 43 source files
усе зелене
```

А тепер — «дрібниця». З `--break` скрипт копіює крок у тимчасову папку і змінює там один рядок парсера: відносні посилання більше не стають повними.

```text
$ python examples/ci_cd/ci_by_hand.py steps/12_ci_cd --break
зміна в копії: news_hub/parser.py — `return href if href.startswith("http") else BASE_URL + href` → `return href`
✗ швидкі тести  код 1    8.5 с  3 failed, 318 passed, 296 deselected in 5.39s
зупинка: наступні перевірки не запускались
$ echo $?
1
```

??? question "Подумай: скрипт працює. Що в ньому болить як у «системі перевірок» команди з кількох людей?"
    Його треба **не забути запустити**. Він працює на твоєму Python і твоїх версіях пакетів, а не на тих, що обіцяє проєкт. Результат бачиш лише ти — у PR його немає, і той, хто зливає, мусить вірити на слово. Він іде понад хвилину, перевірка за перевіркою, хоча частина перевірок незалежна. І він не перевіряє PostgreSQL, образ, стек за nginx.

    GitHub Actions бере саме ці команди і запускає їх сам, на чистих машинах, на кожну зміну, паралельно, і показує результат у PR. Нової логіки перевірок у YAML немає — лише «коли» і «де».

Скрипт спирається на одне правило, на якому стоїть увесь CI: **крок зелений, коли команда завершилась з кодом виходу `0`**. Це той самий контракт, що в `set -e` у `scripts/smoke.sh` і `backup.sh` (крок 11):

```bash
bash -c 'set -euo pipefail; echo "крок 1"; false; echo "крок 2"'; echo "код виходу: $?"
```

```text
крок 1
код виходу: 1
```

`крок 2` не надрукувався: перша команда з ненульовим кодом зупинила скрипт. Так само в job: крок з кодом не `0` — червоний, наступні кроки не йдуть.

## Анатомія workflow { #anatomy }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    E["подія: push, pull_request,<br>workflow_dispatch"]
    F{"on: гілки, paths —<br>запускати?"}
    N["workflow не стартує:<br>у PR немає перевірки"]
    W["workflow = jobs"]
    J1["job: окрема чиста VM<br>runs-on: ubuntu-latest"]
    S1["services: контейнери<br>поруч з job"]
    ST["steps по черзі: uses (готова дія)<br>або run (команда)"]
    R{"код виходу кроку<br>= 0?"}
    OK["job зелений"]
    BAD["job червоний,<br>наступні кроки не йдуть"]
    E --> F
    F -- "так" --> W --> J1 --> ST --> R
    F -- "ні" --> N
    S1 -.-> J1
    R -- "так, усі кроки" --> OK
    R -- "ні" --> BAD

    class E,W,J1,S1,ST step
    class F,R decision
    class OK success
    class BAD error
    class N warning
```

Прочитаймо схему зверху вниз.

**Workflow** — файл `.github/workflows/*.yml` у корені репозиторію. У нас — `news_hub.yml` з назвою `news_hub — CI/CD`. GitHub шукає workflow лише в цій папці, тому файл не лежить у `steps/12_ci_cd`.

**Подія** (`on`) — що запускає workflow: `push`, `pull_request`, `workflow_dispatch` (кнопка). Фільтри `branches` і `paths` вирішують, чи стартувати на цю подію.

**Job** — набір кроків на окремій **чистій віртуальній машині** (runner). Jobs ідуть паралельно, якщо немає `needs`. У нас: `tests`, `min-versions`, `postgres`, `types`, `supply-chain`, `docker`, `publish`.

**Step** — або `uses: дія@версія` (готова дія з Marketplace, наприклад `actions/checkout@v5`), або `run: команда` (`run: pytest -q`). Кроки одного job ідуть по черзі.

**Services** — контейнери поруч з job, доступні на `localhost:порт`. У нас — PostgreSQL 16 і Redis 7 у job `postgres`.

**Matrix** — один job у кількох варіантах: `python: ["3.11", "3.13"]` дає два запуски `tests`.

**Secrets і `GITHUB_TOKEN`** — секрети репозиторію й тимчасовий токен прогону; `secrets.GITHUB_TOKEN` використовує `publish` ([розділ 4](permissions_and_publish.md#permissions)).

## Старт: workflow Django-книги { #start }

Основа workflow — `.github/workflows/django-tests.yml` з [Django-книги](https://nikoriak.dev/notes_chat_app/) (про це — коментар у першому рядку `news_hub.yml`). Скорочено:

```yaml title="notes_chat_app/.github/workflows/django-tests.yml (скорочено)"
on:
  push:
    branches: [ main, master ]
    paths: ['notes_app/**', 'notes_project/**', 'templates/**', 'static/**', 'requirements.txt', ...]
  pull_request:
    branches: [ main, master ]
    paths: [ ... ]
  workflow_dispatch:

jobs:
  unit-and-integration:
    runs-on: ubuntu-latest
    services:
      db:
        image: postgres:16-alpine
        env: {POSTGRES_DB: notes_db, POSTGRES_USER: notes_user, POSTGRES_PASSWORD: notes_pass}
        ports: [5432:5432]
        options: --health-cmd pg_isready ...
    env:
      DATABASE_URL: postgres://notes_user:notes_pass@localhost:5432/notes_db
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: {python-version: "3.12"}
      - uses: actions/cache@v4
        with: {path: ~/.cache/pip, key: ...}
      - run: pip install -r requirements.txt
      - run: python manage.py check
      - run: |
          python manage.py test \
            notes_app.tests.test_models \
            notes_app.tests.test_services \
            ...
      - run: |
          coverage run manage.py test notes_app.tests.test_models ...
          coverage report --show-missing
  selenium-e2e:
    needs: unit-and-integration
    services:
      selenium: {image: "selenium/standalone-chrome:latest", ...}
```

Тут уже багато правильного — це лишаємо:

- PostgreSQL як `services` з healthcheck — тести на тій самій базі, що в продакшні;
- `paths` — workflow не запускається, коли змінились файли, що до проєкту не стосуються;
- кеш pip, `workflow_dispatch` (кнопка «Run workflow»), `needs` — повільні E2E лише після швидких тестів;
- перевірка конфігурації (`manage.py check`) перед тестами.

А тригери, список тестів руками, подвійний прогін для покриття й відсутність `permissions` — міняємо. Тригери — тут, решта — у [наступних розділах](what_to_check.md#test-list).

## Зміна 1. `pull_request` без `branches` { #pull-request }

```yaml
  pull_request:
    branches: [ main, master ]
```

??? question "Подумай: `branches: [main, master]` у `pull_request`. Про яку гілку тут ідеться — ту, з якої PR, чи ту, в яку?"
    Про ту, **в яку** PR хочуть злити (base). Гілка, з якої PR прийшов (head), цим фільтром не перевіряється. Отже, PR у будь-яку іншу гілку, крім `main` і `master`, цей workflow не запускає зовсім.

Коли одна робота продовжує іншу, ще не злиту, PR відкривають не в `main`, а в гілку попереднього PR. На такому PR цей workflow **не запуститься зовсім** — і червоного хрестика не буде, бо не буде й перевірки.

!!! warning "Відсутність перевірки виглядає як успіх"
    Червоний статус видно — його виправлять. Відсутній статус у PR без обов'язкових перевірок виглядає як «усе гаразд»: PR зливають, і ніхто не помічає, що CI не запускався.

У `news_hub.yml` `branches` у `pull_request` немає:

```yaml title=".github/workflows/news_hub.yml"
on:
  push:
    branches: [main]
    paths:
      - 'steps/12_ci_cd/**'
      - '.github/workflows/news_hub.yml'
      - '.gitleaks.toml'
  pull_request:                      # без branches: PR у будь-яку гілку (зокрема PR поверх іншого PR)
    paths:
      - 'steps/12_ci_cd/**'
      - '.github/workflows/news_hub.yml'
      - '.gitleaks.toml'
  workflow_dispatch:
```

## Зміна 2. `push` — лише `main` { #push }

Друга половина — `push`. Якщо `push` без обмеження гілок, кожен коміт у гілці PR перевіряється **двічі**: на подію `push` (у гілку) і на подію `pull_request` (у PR). Хвилини раннерів подвоюються, а статус у PR потрібен один.

Тому `push` — лише в `main`: це коміти, які вже злиті, і саме звідти йде публікація образу ([розділ 4](permissions_and_publish.md#publish)). Гілки PR перевіряє `pull_request`.

`workflow_dispatch` — кнопка **Run workflow** у вкладці Actions: запустити вручну, наприклад після збою раннера, без нового коміту.

## Зміна 3. `paths` — і сам workflow теж { #paths }

`paths` у `news_hub.yml` — три маски: усе в папці кроку, **сам файл workflow** і `.gitleaks.toml` у корені.

??? question "Подумай: навіщо в `paths` сам `.github/workflows/news_hub.yml`? Він же не код застосунку."
    Бо це код **перевірок**. Змінив workflow — треба перевірити, що він працює. Без цієї маски PR, який змінює лише YAML (наприклад, ламає відступ чи прибирає крок з тестами), не запустив би жодного прогону — і зламаний workflow доїхав би до `main` непоміченим. Те саме з `.gitleaks.toml`: розширений allowlist сканера секретів має пройти через job `supply-chain` ([розділ 2](what_to_check.md#supply-chain)), як і будь-яка інша зміна правил.

Інші кроки й книга до цього workflow не стосуються: їх перевіряють [`steps.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/steps.yml) (маска `steps/**`) і [`docs.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/docs.yml) (`docs/**`, `mkdocs.yml`, лише на `push`).

## Результат: які workflows запустяться { #result }

Щоб не гадати, тригери можна прочитати як дані. Скрипт [`triggers.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/triggers.py) бере три файли з `.github/workflows/`, для кожного випадку (подія, гілка, змінений файл) перевіряє `on` → `branches` → `paths` і друкує, чи стартує workflow. Маски спрощені (`**` — будь-що, `*` — у межах однієї папки), для цих файлів цього досить.

```python title="examples/ci_cd/triggers.py"
import re
import sys
from pathlib import Path

import yaml


def glob(pattern: str) -> re.Pattern[str]:
    rx = re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*")
    return re.compile(rx + "$")


def runs(wf: dict, event: str, branch: str, files: list[str]) -> bool:
    on = wf.get("on", wf.get(True))          # PyYAML читає ключ `on` як True
    if event not in on:
        return False
    rule = on[event] or {}
    if "branches" in rule and branch not in rule["branches"]:
        return False
    if "paths" in rule and not any(glob(p).match(f) for p in rule["paths"] for f in files):
        return False
    return True


workflows = {p.stem: yaml.safe_load(p.read_text(encoding="utf-8")) for p in sorted(Path(sys.argv[1]).glob("*.yml"))}
cases = [
    ("pull_request", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("pull_request", "main", ["steps/11_compose_deploy/README.md"]),
    ("pull_request", "main", ["docs/tutorials/12_ci_cd/index.md"]),
    ("pull_request", "main", [".github/workflows/news_hub.yml"]),
    ("push", "feature-a", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["steps/12_ci_cd/news_hub/api.py"]),
    ("push", "main", ["docs/tutorials/12_ci_cd/index.md"]),
]
print(f"{'подія':<13} {'гілка':<10} {'змінено':<34} " + " ".join(f"{n:<9}" for n in workflows))
for event, branch, files in cases:
    marks = " ".join(f"{'так' if runs(wf, event, branch, files) else 'ні':<9}" for wf in workflows.values())
    print(f"{event:<13} {branch:<10} {files[0]:<34} {marks}")
```

```text
$ python examples/ci_cd/triggers.py .github/workflows
подія         гілка      змінено                            docs      news_hub  steps
pull_request  main       steps/12_ci_cd/news_hub/api.py     ні        так       так
pull_request  feature-a  steps/12_ci_cd/news_hub/api.py     ні        так       так
pull_request  main       steps/11_compose_deploy/README.md  ні        ні        так
pull_request  main       docs/tutorials/12_ci_cd/index.md   ні        ні        ні
pull_request  main       .github/workflows/news_hub.yml     ні        так       ні
push          feature-a  steps/12_ci_cd/news_hub/api.py     ні        ні        ні
push          main       steps/12_ci_cd/news_hub/api.py     ні        так       так
push          main       docs/tutorials/12_ci_cd/index.md   так       ні        ні
```

Для `pull_request` «гілка» — це base, куди PR зливають.

- Рядок 2: PR поверх іншого PR (base `feature-a`) перевіряється так само, як PR у `main`.
- Рядок 6: push у гілку PR сам по собі нічого не запускає — перевірку дає подія `pull_request`, один прогін на коміт.
- Рядок 4: зміна лише в книзі не запускає тестів; книгу збирає `docs.yml` після push у `main`.

Те саме з тригером Django-книги — повертаємо `branches: [main]` у `pull_request` копії `news_hub.yml`:

```text
$ python examples/ci_cd/triggers.py <папка з копією>
подія         гілка      змінено                            news_hub
pull_request  main       steps/12_ci_cd/news_hub/api.py     так
pull_request  feature-a  steps/12_ci_cd/news_hub/api.py     ні
```

PR у `feature-a` лишився б без перевірки — тієї самої тиші, з якої почалась сторінка.

!!! note "`paths` і обов'язкові перевірки"
    Якщо в налаштуваннях гілки перевірка `news_hub — CI/CD` позначена обов'язковою (branch protection, required checks), а PR змінює лише `docs/`, workflow через `paths` не стартує — і обов'язкова перевірка лишається в стані «очікує», PR не зливається. Обов'язковими роблять перевірки, які запускаються на кожен PR, або прибирають `paths` у таких workflow.

## Зміна 4. `concurrency` — застарілий прогін скасовується { #concurrency }

```yaml
concurrency:                         # новий push у той самий PR скасовує попередній прогін
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: true
```

Група — назва workflow плюс `ref`: для PR це `refs/pull/<номер>/merge`, для push у `main` — `refs/heads/main`. Поки в групі йде прогін, а приходить новий, старий скасовується: результат для коміту, якого вже немає на вершині PR, нікому не потрібен.

??? question "Подумай: ти зробив три push у PR за дві хвилини. Скільки прогонів дійдуть до кінця?"
    Один — для останнього коміту. Перший скасується, коли прийде другий, другий — коли прийде третій. Раннери не витрачають по 10 хвилин на коміти, які вже ніхто не зливатиме.

!!! warning "Та сама група — і для `main`"
    Ключ однаковий і для push у `main`. Два злиття поспіль — і прогін першого скасовується разом з його `publish`; образ опублікує другий прогін, з новішого коміту. Для `latest` це те, що треба. Якщо ж кожен коміт `main` мусить отримати свій образ `sha-…`, скасування роблять лише для PR: `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.

## Зміна 5. Одна папка — один рядок { #working-directory }

Workflow лежить у корені репозиторію, а проєкт — у `steps/12_ci_cd`. Щоб не писати `cd steps/12_ci_cd && …` у кожному кроці (і не забути це в одному з них):

```yaml
env:
  PROJECT: steps/12_ci_cd

defaults:
  run:
    working-directory: steps/12_ci_cd
```

- `defaults.run.working-directory` — для всіх `run:`: `pip install -r requirements-dev.txt`, `pytest`, `./scripts/smoke.sh` виконуються в папці кроку.
- `env.PROJECT` — для `with:` дій, яким `working-directory` не діє: `cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt` (ключ кешу pip — з файлів залежностей кроку) і `context: ${{ env.PROJECT }}` у збірці образу.

## Правило { #rule }

!!! tip "Правило"
    `pull_request` — без `branches`, з `paths`, і в `paths` — сам файл workflow. `push` — лише `main`, звідки йде публікація. `concurrency` скасовує застарілі прогони. Відсутній прогін небезпечніший за червоний: він виглядає як успіх.

## Підсумок { #summary }

- CI запускає ті самі команди, що й ти руками; контракт один — код виходу `0` означає «зелено».
- Workflow — файл у `.github/workflows/`; job — окрема чиста VM; step — `uses` або `run`.
- `branches` у `pull_request` — це base PR. Без `branches` перевіряються PR у будь-яку гілку, зокрема PR поверх PR.
- `push` лише в `main` — один прогін на коміт PR і публікація лише зі злитого коду.
- `paths` — з самим workflow і `.gitleaks.toml`; `concurrency` скасовує застарілі прогони.
- Тригери можна перевірити скриптом, що читає YAML, а не вгадувати.

## Перевір себе { #self-check }

1. PR відкрито в гілку `feature-a`. Чи запуститься `news_hub.yml`? А workflow з `pull_request: branches: [main]`?
2. Чому `push` обмежено гілкою `main`?
3. PR змінює лише `.github/workflows/news_hub.yml`. Які workflows запустяться?
4. Що робить `concurrency` з `cancel-in-progress: true`?

??? success "Відповіді"
    1. `news_hub.yml` — так (рядок 2 таблиці). З `branches: [main]` — ні: base PR — `feature-a`, і перевірки в PR не буде зовсім.
    2. Без цього кожен коміт гілки PR перевірявся б двічі (push і pull_request). А з `main` іде публікація образу.
    3. Лише `news_hub.yml` (рядок 5): сам workflow є в його `paths`. `steps.yml` і `docs.yml` — ні.
    4. Новий прогін у тій самій групі (workflow + ref) скасовує попередній, ще не завершений.

**Далі:** [GitHub Actions pytest: версії Python, PostgreSQL, аудит](what_to_check.md).

**Офіційна документація:** [GitHub Actions: Events](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows) — коли запускається.
