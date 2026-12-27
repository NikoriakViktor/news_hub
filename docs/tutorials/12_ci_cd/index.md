---
title: "GitHub Actions для FastAPI: тести, Docker і публікація"
description: "Як налаштувати CI/CD для проєкту на FastAPI у GitHub Actions: тести на кожен PR, PostgreSQL і Redis, збірка образу й публікація. Крок 12 агрегатора новин."
---

# GitHub Actions для FastAPI: тести, Docker і публікація

**Коротко.** GitHub Actions сам запускає перевірки на кожну зміну: тести на двох версіях Python, PostgreSQL і Redis, збірку Docker-образу й пошук вразливостей. Результат видно в pull request. Коли код злито в `main`, той самий файл публікує готовий образ у реєстрі.

> **Код кроку:** [`steps/12_ci_cd`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/12_ci_cd), workflow — [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) у корені репозиторію.
>
> **Передумови:** [Крок 11. Docker Compose і деплой](../11_compose_deploy/index.md) — є стек nginx → api → PostgreSQL + Redis, міграції окремим сервісом, бекап.

!!! tip "Інтерактивна схема"
    [CI/CD: від PR до образу в ghcr.io](../../interactive/ci_cd_flow.html){ target=_blank }

## Де ми зараз { #where }

За одинадцять кроків у `news_hub` з'явилось 609 тестів (SQLite у пам'яті, fakeredis, локальні aiohttp-сервери, двійник Telegram, FakeLLM), `mypy --strict`, тести образу `pytest -m docker` (крок 10) і стек у Compose (крок 11). Кожна з цих перевірок ловить свій клас помилок.

Тепер на News Hub щодня покладаються мама Дмитра, Тарас і їхні друзі. Зламаний дайджест — це не червоний тест у терміналі, а мама, яка знову вночі гортає канали. Тож перевірки мають запускатися щоразу, а не тоді, коли Дмитро про них згадає.

Але всі вони працюють, лише коли хтось **не забуває** їх запустити. Забути легко: змінив одну функцію, «це ж дрібниця», push — і зламав те, що ламатися не мало. А деякі перевірки локально майже ніхто не запускає: тести на справжній PostgreSQL, на найстарішому обіцяному Python 3.11, з найменшими дозволеними версіями залежностей.

??? question "Подумай: у команді три людини, кожна перед push «зазвичай» запускає тести. Скільки разів на місяць хтось забуде?"
    Точно не скажеш — і в цьому проблема. «Зазвичай» означає «не завжди», а невідомо, коли саме. Навіть одна забута перевірка на місяць — це місяць, протягом якого `main` може бути зламаним, і ніхто цього не знає. Автомат не забуває: він або запускався і показав результат, або не запускався — і це видно.

## Ідея: конвеєр з контролем якості { #idea }

На фабриці деталь не потрапляє на склад, поки не пройде контроль якості. Контролер не вирішує, коли перевіряти: кожна деталь, що зійшла з лінії, проходить ті самі стенди, у тому самому порядку, а результат записують у паспорт деталі. На склад (у реєстр) — лише деталі з усіма відмітками.

- **Деталь** — коміт у pull request.
- **Стенди** — jobs: тести на різних Python, найменші версії, PostgreSQL, типи, образ і стек, залежності й секрети.
- **Паспорт** — галочка чи хрестик у PR з журналом кожного стенду.
- **Склад** — реєстр образів `ghcr.io`, куди потрапляє лише перевірене з `main`.

Цей крок будує саме такий конвеєр — GitHub Actions — і по черзі відповідає на чотири питання: **коли** він запускається, **що** перевіряє, **у якому порядку** і **з якими правами**.

## Проблема { #problem }

Потрібен автомат, який:

- на **кожну** зміну сам збирає проєкт і проганяє всі перевірки — і показує результат прямо в pull request: зелена галочка чи червоний хрестик з журналом;
- перевіряє в кількох середовищах: дві версії Python, мінімальні версії залежностей, справжні PostgreSQL і Redis, зібраний образ і весь стек;
- перевіряє й те, що не є нашим кодом: точні версії пакетів в образі, відомі вразливості в них, секрети в історії git;
- не запускається, коли змінились файли, що до проєкту не стосуються, і не витрачає хвилини на застарілі прогони;
- має лише ті права, які потрібні, і не світить секрети в журналах;
- з `main` публікує готовий до встановлення артефакт — образ Docker у реєстрі.

Перше — **CI** (continuous integration): кожна зміна інтегрується з перевіркою. Останнє — **CD** (continuous delivery): те, що пройшло перевірки в `main`, автоматично стає артефактом, який можна поставити на сервер.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| тригери: PR у будь-яку гілку, push лише в `main`, `paths`, `workflow_dispatch`, `concurrency` | `.github/workflows/news_hub.yml` | [GitHub Actions не запускається: on, branches і paths](triggers.md) |
| сім jobs: matrix Python 3.11 / 3.13, мінімальні версії через `uv`, PostgreSQL + Redis і `alembic check`, `mypy --strict`, залежності й секрети (lock, `pip-audit`, gitleaks), образ + smoke | `news_hub.yml`, `requirements.lock`, `.gitleaks.toml`, `Dockerfile`, `scripts/smoke.sh`, `scripts/make_env.py` | [GitHub Actions pytest: версії Python, PostgreSQL, аудит](what_to_check.md) |
| граф `needs`: що йде паралельно, що чекає; `fail-fast`, `timeout-minutes` | `news_hub.yml` | [GitHub Actions needs: порядок і паралельні jobs](order_and_parallel.md) |
| `permissions`, згенеровані секрети з `::add-mask::`, публікація образу в `ghcr.io` | `news_hub.yml` (`docker`, `publish`) | [GitHub Actions secrets і публікація образу в ghcr.io](permissions_and_publish.md) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 11: перевірки — якщо не забули"]
        direction LR
        D0["розробник"] --> M0{"запустив pytest,<br>mypy, smoke?"}
        M0 -- "так" --> P0["push у main"]
        M0 -- "ні" --> X0["push у main<br>без перевірки"]
        P0 --> S0["сервер:<br>git pull, up --build"]
        X0 --> S0
    end
    subgraph NEW ["крок 12: перевірки — на кожен PR"]
        direction LR
        D1["розробник<br>push у гілку PR"] --> GA["GitHub Actions<br>news_hub.yml"]
        GA --> J["tests ×2, min-versions, postgres,<br>types, supply-chain → docker"]
        J --> PR{"усі jobs<br>зелені?"}
        PR -- "так" --> MG["merge у main"]
        PR -- "ні" --> FX["червоний хрестик<br>і журнал у PR"]
        MG --> PB["publish:<br>образ у ghcr.io"]
    end
    OLD --> NEW

    class D0,P0,S0,D1,GA,MG step
    class M0,PR decision
    class X0,FX error
    class J warning
    class PB success
```

- **Workflow лише вирішує, коли й де.** Кожен job запускає ті самі команди, що й ти локально: `pytest`, `mypy --strict news_hub`, `pytest -m docker`, `./scripts/smoke.sh`. Нової логіки перевірок у YAML немає.
- **Код застосунку не змінився.** Від кроку 11 до 12 у `news_hub/` змінились лише два рядки `api.py`: версія `0.12.0` і назва кроку в описі API. Додались два скрипти, `requirements.lock`, workflow і `.gitleaks.toml`; `Dockerfile` ставить залежності з lock.
- **CD тут — це публікація образу**, а не деплой. Сервер оновлюється, як у кроці 11, свідомою командою; [чому так](permissions_and_publish.md#auto-deploy).

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) | 7 jobs: `tests` (matrix), `min-versions`, `postgres`, `types`, `supply-chain`, `docker`, `publish` | новий (у корені репозиторію) |
| [`requirements.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.lock) | точні версії з sha256: 69 записів, 68 пакетів; `uv pip compile --universal --python-version 3.11 --generate-hashes` | новий |
| [`.gitleaks.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/.gitleaks.toml) | стандартні правила gitleaks + allowlist восьми навчальних значень (зокрема зразковий ключ WebSocket з RFC 6455), кожне точним рядком | новий (у корені репозиторію) |
| [`scripts/smoke.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/smoke.sh) | 12 перевірок усього стеку через nginx: готовність, вхід, `401` без токена, збір, `/docs` → 404, заголовки безпеки, nginx без версії, WebSocket `/ws/news`, Mini App `/app`, база без портів; завжди `down -v` | новий |
| [`scripts/make_env.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/make_env.py) | `.env` з `.env.example` і випадковими секретами; хеш пароля адміна; існуючий `.env` не чіпає | новий |
| [`CLAUDE.md`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/CLAUDE.md) | команда smoke, де живе CI, правило «нижня межа в `requirements.txt` — справжня», lock після зміни `requirements.txt`, allowlist gitleaks | змінений |
| [`docker-compose.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/docker-compose.yml), [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/Dockerfile) | тег образу `news_hub:12`; `Dockerfile` — `pip install --require-hashes -r requirements.lock` | змінений |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py) | `version="0.12.0"` і рядок «Крок 12: CI/CD.» в описі API | змінений |
| `news_hub/` (решта), `tests/`, `migrations/`, `nginx/` | з кроку 11 | без змін |

Поруч живуть ще два workflow репозиторію: [`steps.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/steps.yml) проганяє `pytest -q` у кожному кроці `steps/01…12` і в `examples/meteo_api` (Python 3.13, без Docker і PostgreSQL), [`docs.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/docs.yml) збирає цю книгу й публікує на GitHub Pages.

Повна структура проєкту й інструкції запуску всіх попередніх кроків — у [`README.md` кроку](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/README.md).

## Порядок читання { #reading-order }

1. [GitHub Actions не запускається: on, branches і paths](triggers.md) — анатомія workflow, тригери, `paths`, `concurrency`.
2. [GitHub Actions pytest: версії Python, PostgreSQL, аудит](what_to_check.md) — сім jobs і що ловить кожен; мінімальні версії, `alembic check`, lock, `pip-audit`, gitleaks, smoke.
3. [GitHub Actions needs: порядок і паралельні jobs](order_and_parallel.md) — граф `needs`, хвилі, `fail-fast`.
4. [GitHub Actions secrets і публікація образу в ghcr.io](permissions_and_publish.md) — `GITHUB_TOKEN`, `::add-mask::`, образ у `ghcr.io`, автоматичний деплой чи ні.
5. [Контрольна точка](checkpoint.md) — перевірки, практика, самоперевірка.

Теорія до кроку — [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md) і [Частина VII. Тестування API](../../07_testing/README.md).

## Запуск { #run }

Усе, що робить CI, запускається локально тими самими командами. З папки кроку `steps/12_ci_cd`:

```bash
pip install -r requirements-dev.txt
pytest -m unit -q                 # 321 passed, 296 deselected — так починає job tests
pytest -q                         # 609 passed, 8 deselected
mypy --strict news_hub            # Success: no issues found in 43 source files
pytest -m docker -q               # 6 passed, 611 deselected (потрібен Docker)

ADMIN_PASSWORD=… python scripts/make_env.py   # .env з випадковими секретами (якщо .env ще немає)
ADMIN_PASSWORD=… ./scripts/smoke.sh            # стек через nginx; наприкінці «smoke: усе гаразд» і down -v
```

Перші три команди разом, по черзі й з зупинкою на першій червоній, — це [`examples/ci_cd/ci_by_hand.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ci_cd/ci_by_hand.py) з [розділу 1](triggers.md#plain-python).

Job `supply-chain` локально (`uv`; gitleaks — з кореня репозиторію, через Docker):

```bash
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
git diff --exit-code -- requirements.lock     # нічого — lock відповідає requirements.txt
uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off   # No known vulnerabilities found
cd ../.. && docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner --log-opts="--exclude=refs/remotes/origin/gh-pages --all"   # no leaks found
```

Job `postgres` локально — з PostgreSQL 16 і Redis 7 (окремими контейнерами або з `docker-compose.dev.yml` кроку 11):

```bash
export TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test
export TEST_REDIS_URL=redis://localhost:6379/15
export DATABASE_URL=$TEST_DATABASE_URL
alembic upgrade head && alembic check     # No new upgrade operations detected.
pytest -q                                 # 609 passed, 8 deselected
```

Job `min-versions` — через [`uv`](https://docs.astral.sh/uv/):

```bash
uv venv --python 3.11 .venv
uv pip install --resolution lowest-direct -r requirements-dev.txt
.venv/bin/pytest -q                       # 609 passed, 8 deselected, 1 warning
```

Усі ці числа — з локального запуску 2026-12-16 на Linux-копії кроку (виводи й нюанси — у [контрольній точці](checkpoint.md#check)). Прогонів GitHub Actions для цієї сторінки не запускали: тут лише локальні запуски тих самих команд. Одна знахідка цих запусків — повний `pytest -q` на Python 3.11 з найновішими пакетами зависає на одному тесті ([Дві версії Python](what_to_check.md#matrix)).

## Порівняння з кроком 11 { #diff }

```bash
git diff --no-index --stat steps/11_compose_deploy steps/12_ci_cd
git diff --no-index steps/11_compose_deploy/scripts steps/12_ci_cd/scripts
```

Рядки виводу без файлів кешу (`__pycache__`, `.mypy_cache`), 2026-12-16:

```text
 steps/{11_compose_deploy => 12_ci_cd}/CLAUDE.md                             |   13 +-
 steps/{11_compose_deploy => 12_ci_cd}/Dockerfile                            |   15 +-
 steps/{11_compose_deploy => 12_ci_cd}/README.md                             |   37 +-
 steps/{11_compose_deploy => 12_ci_cd}/docker-compose.yml                    |    4 +-
 steps/{11_compose_deploy => 12_ci_cd}/news_hub/api.py                       |    4 +-
 /dev/null => steps/12_ci_cd/requirements.lock                               | 2463 +++++++++++++++++++++++++++++++++++
 /dev/null => steps/12_ci_cd/scripts/make_env.py                             |   43 +
 /dev/null => steps/12_ci_cd/scripts/smoke.sh                                |   60 +
```

2463 рядки lock — це хеші: по кілька sha256 на кожну з 69 версій (68 пакетів, `soupsieve` — двічі). Головна зміна кроку — поза папкою: `.github/workflows/news_hub.yml` (і `.gitleaks.toml` поруч). Workflow живе в корені репозиторію, бо GitHub шукає їх лише в `.github/workflows/`; на папку кроку він посилається через `env.PROJECT: steps/12_ci_cd` і `defaults.run.working-directory`.

## Що далі { #next }

Почни з розділу [GitHub Actions не запускається: on, branches і paths](triggers.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

Це останній крок Zero to Hero: `news_hub` пройшов шлях від парсера HTML до сервісу, який перевіряє кожну свою зміну. Далі:

- [News Hub Deep Dive](../../deep_dive/README.md) — та сама фінальна версія `steps/12_ci_cd`, але не «як ми сюди дійшли», а «як воно влаштоване зараз»: модулі, життєвий цикл запиту, модель даних, карта тестів, CI.
- [Практика](../../labs/README.md) — лабораторні до кожного кроку й фінальна лаба на `steps/12_ci_cd`.

**Офіційна документація:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — `on`, `jobs`, `needs`, `permissions`.
