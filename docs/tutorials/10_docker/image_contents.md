---
title: ".dockerignore для Python: приклад і менший образ"
description: "Приклад .dockerignore для Python-проєкту: як прибрати з образу .env, .venv і тести, чому секрет лишається в шарі, requirements-dev.txt і розмір до та після."
---

# .dockerignore для Python: приклад і менший образ

**Коротко.** `COPY . .` копіює в образ усю папку, разом з `.env`, `.venv` і тестами, а `.gitignore` Docker не читає. Створи файл `.dockerignore` з рядками `.env`, `.venv`, `**/__pycache__`, `tests`. Секрет, який уже потрапив у шар, командою `rm` не прибрати, тому не пускай його туди.

> Крок 10 · розділ 1 з 4. Код: [`.dockerignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/.dockerignore), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements.txt), [`requirements-dev.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements-dev.txt).
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

> **Що ти винесеш з цього розділу.** Ти збереш перший образ News Hub зі «звичайного» Dockerfile і побачиш, що в нього потрапили твої ключі, локальне оточення на сотні мегабайтів і інструменти для тестів. Потім двома маленькими файлами — `.dockerignore` і `requirements-dev.txt` — зменшиш образ більш ніж удвічі і приберіш із нього все, чого там бути не повинно.

## Docker за хвилину { #glossary }

| Слово | Що це | У News Hub |
|---|---|---|
| **образ** (image) | незмінний знімок файлової системи + команда запуску; збирається з `Dockerfile` | `news_hub:10` |
| **шар** (layer) | результат однієї інструкції `Dockerfile`; образ — стос шарів, спільні шари не дублюються | `pip install` — 231 МБ, код — 872 кБ |
| **контейнер** | запущений з образу процес зі своєю файловою системою, мережею й користувачем | `api`, `redis` |
| **том** (volume) | каталог, що живе окремо від контейнера: контейнер видалили — дані лишились | `news_data` → `/data` |
| **мережа** | контейнери в одній мережі бачать одне одного за іменем | `news`: `redis://redis:6379` |
| **реєстр** | сховище образів (Docker Hub, GHCR) | крок 12 |
| **контекст збірки** | папка, яку `docker build` пакує й віддає Docker; `COPY` бере файли лише з неї | `steps/10_docker` |

Встановлення: [Docker Desktop](https://docs.docker.com/get-started/get-docker/) (Windows, macOS) або Docker Engine (Linux). Перевірка — `docker run --rm hello-world`. Усі виміри цього кроку зроблено на Docker 29.1.3.

## Ідея: валіза у відрядження { #idea }

Уяви, що ти збираєш валізу у відрядження. Найпростіше — висипати в неї всю шафу: точно нічого не забудеш. Але валіза стане важкою, на кордоні її довго перевірятимуть, а заразом ти повезеш і те, що не варто показувати чужим: записник з паролями, ключі від квартири.

Досвідчений мандрівник робить інакше: тримає **список «не брати»** (записник, ключі, зимова куртка) і **окремий список «лише вдома»** (гантелі, швейна машинка). Валіза — лише те, що потрібно в дорозі.

| Валіза | Образ |
|---|---|
| вся шафа | папка проєкту: код, `.env`, `.venv`, тести, кеші |
| список «не брати» | `.dockerignore` |
| «лише вдома» | `requirements-dev.txt`: pytest, mypy, fakeredis |
| валіза | образ: Python, залежності роботи, код |

## Задача { #task }

Запакувати News Hub в образ так, щоб в образі був **застосунок** і нічого більше: ні `.env` з ключами, ні локального `.venv`, ні тестів, ні pytest.

Почнемо з `Dockerfile` стартового шаблону бекенду:

```dockerfile title="Dockerfile стартового шаблону"
FROM python:3.12-slim

WORKDIR /app

# Залежності — окремий шар (кешується)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Код
COPY . .

# Не запускаємо як root
RUN adduser --disabled-password --gecos "" appuser
USER appuser

# uvicorn: 4 worker процеси, 0.0.0.0 для Docker networking
CMD ["uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "4"]
```

Багато чого тут уже правильно: невеликий базовий образ `slim`, залежності окремим шаром перед кодом, користувач без root, `CMD` у формі JSON-масиву. Це й лишаємо.

??? question "Подумай: `COPY . .` — «скопіювати все з папки». Що саме лежить у твоїй папці `steps/09_telegram_bot` після тижня роботи?"
    Код — так. Але ще: `.env` з ключами, які ти поклав туди в кроці 7; `.venv` з усіма бібліотеками; `__pycache__` після кожного запуску; `.mypy_cache`; файл бази `news_hub.db`; тести; `.claude/`. `COPY . .` не відрізняє код від решти — він копіює **все**, що Docker отримав як контекст збірки.

## Старий Dockerfile над News Hub { #old }

Беремо його без змін (лише шлях до застосунку: `news_hub.api:app`) і збираємо в папці кроку 9 — такій, як у розробника: поруч лежать `.env` з ключами й `.venv`, а `.dockerignore` ще немає.

```text
$ time docker build --no-cache --progress=plain -t news_hub:old .
#4 transferring context: 259.38MB 2.7s done
…
real    1m6.355s

$ docker images news_hub:old
IMAGE          ID             DISK USAGE   CONTENT SIZE
news_hub:old   787de106333f       1.01GB          204MB

$ docker history news_hub:old --format '{{.Size}}\t{{.CreatedBy}}'
0B        CMD ["uvicorn" "news_hub.api:app" "--host" "…
0B        USER appuser
73.7kB    RUN /bin/sh -c adduser --disabled-password -…
314MB     COPY . . # buildkit
363MB     RUN /bin/sh -c pip install --no-cache-dir -r…
12.3kB    COPY requirements.txt . # buildkit
8.19kB    WORKDIR /app

$ docker run --rm news_hub:old cat /app/.env
JWT_SECRET=local-dev-secret-do-not-ship-xxxxxxxxxxxxxxxxxxxx
GEMINI_API_KEY=AIza-FAKE-KEY-FOR-BOOK

$ docker run --rm news_hub:old pip list | grep -E "^(pytest|mypy|fakeredis) "
fakeredis                                2.41.0
mypy                                     2.4.1
pytest                                   9.2.0

$ docker run --rm news_hub:old ls -A /app
.claude .coveragerc .env .venv CLAUDE.md Dockerfile README.md alembic.ini data docker-compose.yml examples migrations news_hub postman pyproject.toml pytest.ini requirements.txt tests
```

`.env` тут — навчальний, з несправжніми ключами: ми поклали його в копію проєкту навмисно, як лежить у розробника. `DISK USAGE` — скільки образ займає на диску розпакованим, `CONTENT SIZE` — скільки важать його стиснені шари (приблизно стільки передається в реєстр).

Що бачимо:

- **секрети в образі.** `.env` скопіювався разом з кодом. Хто отримає образ (реєстр, колега, CI), той отримає й ключі;
- **шар `COPY . .` — 314 МБ**: туди потрапив локальний `.venv` (298 МБ у цьому прикладі), зібраний під іншу ОС і для контейнера марний. Більший `.venv` — більший образ;
- **259 МБ контексту** `docker build` пакує й передає Docker при кожній збірці, ще до першої інструкції;
- **pytest, mypy, fakeredis в образі**: у кроці 9 `requirements.txt` спільний для застосунку й тестів, тому шар `pip install` — 363 МБ;
- **у `/app` усе підряд**: тести, Postman, `CLAUDE.md`, `.claude/`, сам `Dockerfile`.

## Зміна 1: `.dockerignore` { #dockerignore }

`COPY . .` копіює **контекст збірки** — усю папку, крім того, що перелічено в `.dockerignore`. `.gitignore` Docker не читає.

??? question "Подумай: `.env` уже є в `.gitignore`. Чому ж він потрапив в образ?"
    Бо `.gitignore` — правило для **git**, а не для Docker. `docker build` нічого не знає про git: він бере папку з диска такою, якою вона є. Файл, якого немає в репозиторії, усе одно лежить на диску і потрапляє в контекст збірки.

    Тому в Docker свій список — `.dockerignore`. Він часто схожий на `.gitignore`, але не збігається: наприклад, `tests/` у git потрібні, а в образі — ні.

```text title=".dockerignore"
# секрети: .env читає Compose/docker run (--env-file), в образ він не йде ніколи
.env
.env.*
!.env.example

# локальне оточення й кеші — сотні МБ, і вони під іншу ОС
.venv/
venv/
**/__pycache__
**/*.py[cod]
**/.mypy_cache
**/.pytest_cache
.coverage
htmlcov/

# локальні дані: база SQLite, дамп Redis
**/*.db
**/*.sqlite3
**/dump.rdb

# розробка: тести, IDE, git, документація для людей
tests/
.git/
.gitignore
.idea/
.vscode/
.claude/
CLAUDE.md
README.md
postman/
examples/
requirements-dev.txt
pytest.ini
.coveragerc

# самі файли збірки — зміна Dockerfile не повинна інвалідувати шар COPY . .
Dockerfile
.dockerignore
docker-compose*.yml
```

Шлях одного файлу від папки до образу:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. папка проєкту"]
        direction LR
        F1["news_hub/api.py"] ~~~ F2[".env"] ~~~ F3["news_hub/__pycache__/<br>api.cpython-312.pyc"]
    end
    subgraph S2 ["2. docker build читає .dockerignore"]
        direction LR
        R1["api.py:<br>жодного збігу"] ~~~ R2[".env:<br>збіг .env"] ~~~ R3["pyc:<br>збіг **/__pycache__"]
    end
    subgraph S3 ["3. контекст збірки"]
        direction LR
        C1["api.py<br>передано Docker"] ~~~ C2[".env, pyc<br>не передано"]
    end
    subgraph S4 ["4. COPY . ."]
        direction LR
        I1["/app/news_hub/api.py<br>в образі"] ~~~ I2["секрету й кешу<br>немає в жодному шарі"]
    end
    S1 --> S2 --> S3 --> S4

    class F1,F2,F3 step
    class R1,R2,R3 decision
    class C1 success
    class C2 warning
    class I1,I2 success
```

### Шаблон рахується від кореня контексту { #root-relative }

Як у `.gitignore` з `/` на початку: `__pycache__` прибирає лише `./__pycache__`, а `news_hub/__pycache__` і `news_hub/bot/__pycache__` доїдуть в образ. У будь-якій папці — `**/__pycache__`. Перевірка — підкласти в копію проєкту кеші, як після запуску тестів, і зібрати образ з `.dockerignore`, де замість `**/__pycache__` і `**/*.py[cod]` стоять `__pycache__` і `*.py[cod]`:

```text
$ docker run --rm news_hub:wrong-ignore find /app -name __pycache__
/app/news_hub/bot/__pycache__
/app/news_hub/__pycache__
$ docker run --rm news_hub:wrong-ignore find /app -name '*.pyc'
/app/news_hub/bot/__pycache__/x.pyc
/app/news_hub/__pycache__/security.cpython-312.pyc
/app/news_hub/__pycache__/api.cpython-312.pyc
/app/news_hub/__pycache__/__init__.cpython-312.pyc
```

З `.dockerignore` кроку (на тій самій копії, з тими самими кешами) не знайдено жодного файлу:

```text
$ docker run --rm news_hub:10 find /app -name '__pycache__' -o -name '*.pyc' | wc -l
0
```

 Так само перевіряє тест `test_local_files_are_not_in_the_image` — і в корені, і в підпапках.

## Зміна 2: два файли залежностей { #requirements }

Правило: **в образ — лише те, що потрібно застосунку для роботи.** Тому `requirements.txt` кроку 9 розділено на два:

```text title="requirements.txt — лише залежності роботи; вони й ідуть в образ"
pydantic>=2.14
beautifulsoup4>=4.12
…
fastapi>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
uvicorn[standard]>=0.30
…
aiogram>=3.32
bcrypt>=4.0
httpx>=0.28.1
```

```text title="requirements-dev.txt — розробка й тести"
-r requirements.txt
fastapi[standard]>=0.166
fakeredis>=2.26
httpx2>=2.0
pytest>=8
pytest-asyncio>=0.24
pytest-cov>=5
mypy>=1.10
```

```diff title="requirements.txt: крок 9 → крок 10 (без коментарів)"
-fastapi[standard]>=0.166
+fastapi>=0.166
 …
 bcrypt>=4.0
-fakeredis>=2.26
 httpx>=0.28.1
-httpx2>=2.0
-pytest>=8
-pytest-asyncio>=0.24
-pytest-cov>=5
-mypy>=1.10
```

`fastapi[standard]` — це FastAPI плюс команда `fastapi dev` і її помічники (автоперезапуск, гарний журнал). Вона потрібна тобі під час розробки; в контейнері застосунок запускає `uvicorn` напряму (`CMD` у [розділі 4](health_shutdown.md#stop)), тож в образ іде звичайний `fastapi`.

`Dockerfile` ставить лише `requirements.txt`, а `requirements-dev.txt` ще й записано в `.dockerignore`. Локально тепер ставимо `pip install -r requirements-dev.txt` — застосунок разом з інструментами.

??? question "Подумай: тести проходять локально з fakeredis. Чи доводить це, що образ без fakeredis теж працює?"
    Ні, і саме тому в кроці є окремі тести образу (`pytest -m docker`, [контрольна точка](checkpoint.md#check)). Вони збирають справжній образ і перевіряють зокрема, що `import pytest` / `mypy` / `fakeredis` у ньому **падає**, а контейнер стає `healthy`. Звичайні тести перевіряють код, тести образу — пакування.

!!! note "А fakeredis?"
    `REDIS_URL=fakeredis://` працює лише там, де встановлено fakeredis, — у тестах і локально. В образі його немає, тому контейнеру завжди потрібен справжній Redis (`REDIS_URL=redis://…`). Це навмисно: продакшн не повинен тихо працювати на Redis у пам'яті.

## Результат { #result }

Той самий News Hub, зібраний з `Dockerfile` і `.dockerignore` кроку 10:

```text
$ time docker build --no-cache --progress=plain -t news_hub:10 .
#6 transferring context: 712.25kB 0.0s done
…
#8 DONE 32.4s                ← RUN pip install
…
real    0m44.493s

$ docker images news_hub:10
IMAGE         ID             DISK USAGE   CONTENT SIZE
news_hub:10   d358da22c024        460MB         94.7MB

$ docker run --rm news_hub:10 ls -A /app
alembic.ini
data
migrations
news_hub
pyproject.toml
requirements.txt

$ docker run --rm news_hub:10 python -c "import pytest"
ModuleNotFoundError: No module named 'pytest'
```

| Що | Старий Dockerfile, крок 9 | Крок 10 |
|---|---|---|
| контекст збірки | 259.38 МБ | 712.25 кБ |
| шар коду `COPY . .` | 314 МБ | 872 кБ (60 файлів у `/app`) |
| шар залежностей | 363 МБ | 231 МБ |
| образ (`DISK USAGE`) | 1.01 ГБ | 460 МБ (з них базовий `python:3.12-slim` — 179 МБ) |
| збірка без кешу | 1 хв 6 с | 44 с |
| `.env` в образі | є | немає |
| pytest, mypy, fakeredis | є | немає |

Розміри — так, як їх показує `docker images` на машині, де збирали; на іншій версії Docker цифри трохи відрізнятимуться, співвідношення — ні.

!!! warning "Видалити секрет пізніше — не допоможе"
    `RUN rm .env` у наступному рядку Dockerfile прибере файл з останнього шару, але не з попереднього: образ — стос шарів, і кожен можна дістати (`docker save`, `docker history`). Секрет не має потрапляти в жоден шар. Те саме з `ENV API_KEY=…` у Dockerfile: `docker history` і `docker inspect` покажуть його кожному ([Знайди помилку](checkpoint.md#find-bug)).

??? question "Подумай: код у `/app` займає менше мегабайта, залежності — 231 МБ, базовий образ — 179 МБ. Що з цього змінюється найчастіше і що це означає для збірки?"
    Найчастіше змінюється код — і він же найменший. Якщо код лежить **окремим** шаром наприкінці, то після зміни коду перезбирається і передається в реєстр лише цей мегабайт, а 400 МБ залежностей і Python беруться з кешу. Про це — наступний розділ, [Docker кеш: чому pip install щоразу заново](layers_cache.md).

## Правило { #rule }

!!! tip "Правило"
    В образ — лише те, що потрібно застосунку для роботи. Усе локальне (`.env`, `.venv`, кеші, бази) і все для розробки (тести, pytest, mypy, IDE) — у `.dockerignore` і `requirements-dev.txt`. Шаблони в `.dockerignore` — від кореня контексту: для будь-якої папки — `**/`.

## Підсумок { #summary }

1. **`COPY . .` копіює контекст збірки** — усю папку, а не лише код. `.gitignore` Docker не читає.
2. **`.dockerignore`** відсіює секрети, `.venv`, кеші, бази й файли розробки ще до збірки: контекст — 712 кБ замість 259 МБ.
3. **`requirements-dev.txt`** — pytest, mypy, fakeredis лише локально й у CI; шар залежностей — 231 МБ замість 363 МБ.
4. **Шаблони — від кореня**: `**/__pycache__`, а не `__pycache__`.
5. **Секрет, що потрапив у шар, лишається там назавжди** — його треба не пускати, а не видаляти.

## Довідка { #reference }

| Команда | Що показує |
|---|---|
| `docker images <образ>` | розмір образу (`DISK USAGE`, `CONTENT SIZE`) |
| `docker history <образ>` | шари й їхні розміри; `--no-trunc` — повні інструкції |
| `docker run --rm <образ> ls -A /app` | що лежить в образі |
| `docker run --rm <образ> pip list` | які бібліотеки встановлено |
| `transferring context: …` у виводі `docker build` | скільки даних пішло в контекст збірки |

## Перевір себе { #check }

1. Чому `.env` в `.gitignore` не захищає образ?
2. Чим погано мати pytest в образі, якщо він «нічого не робить»?
3. Ти додав у `.dockerignore` рядок `*.db`. Чи потрапить в образ `data/old.db`?

??? success "Відповіді"

    1. `docker build` бере файли з диска, а не з git. `.gitignore` для нього не існує; потрібен `.dockerignore`.
    2. Більший образ — довше завантаження і більше коду, в якому можуть знайти вразливість. І образ перестає бути «лише застосунком»: його поведінка залежить від того, що ще випадково встановлено.
    3. Так: `*.db` — лише корінь контексту. Для будь-якої папки — `**/*.db`, як у `.dockerignore` кроку.

**Далі:** [Docker кеш: чому pip install щоразу заново](layers_cache.md) — чому порядок інструкцій вирішує, скільки триває перезбирання.
