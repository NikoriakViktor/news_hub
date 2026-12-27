---
title: "Docker non-root user: права на volume і змінні .env"
description: "Як запустити Python-контейнер не від root: useradd з UID, USER, права на том, помилка permission denied, змінні через env-file і чому localhost не працює."
---

# Docker non-root user: права на volume і змінні .env

**Коротко.** Створи в `Dockerfile` користувача з постійним номером, наприклад `useradd --uid 10001 app`, і додай `USER app`. Папку для даних віддай цьому користувачу й під'єднай як том, інакше буде `permission denied`. Секрети передавай через `--env-file`. А `localhost` у контейнері означає сам контейнер.

> Крок 10 · розділ 3 з 4. Код: [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile), [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/security.py).
> Теорія: [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

> **Що ти винесеш з цього розділу.** Від чийого імені працює застосунок у контейнері, де він тримає базу, щоб вона пережила нову версію, як отримує секрети і чому `localhost` раптом перестає означати «мій комп'ютер».

## Задача { #task }

Образ зібрано. Тепер — від чийого імені він працює, де пише базу і як отримує налаштування:

- зламаний процес не повинен отримати root і переписати код застосунку;
- база не повинна зникати разом з контейнером;
- `REDIS_URL`, `JWT_SECRET`, ключі — при запуску, а не в образі;
- інші контейнери й твій комп'ютер мають достукатися до API.

## Спершу — без Docker { #plain-python }

Як це було до кроку 10, коли ти запускав `fastapi dev` у себе:

| Питання | Відповідь без Docker | Чим це погано на сервері |
|---|---|---|
| від чийого імені? | від тебе: твій користувач може писати будь-куди у твоїй домашній папці | зламаний процес може переписати код і прочитати все, що читаєш ти |
| де база? | `news_hub.db` у папці проєкту | папка проєкту = код; оновив код (`git pull`, нова версія) — ризикуєш і даними |
| звідки секрети? | `export JWT_SECRET=…` у терміналі або `.env` поруч з кодом | секрет живе поруч з кодом, легко потрапляє туди, куди не треба |
| як знайти Redis? | `localhost:6379` — твій комп'ютер | у контейнера свій `localhost` |

Docker не скасовує жодного з цих питань — він змушує відповісти на них **явно**.

## Ідея: номер у готелі { #idea }

Гість у готелі живе в номері, але номер не його:

- **меблі й стіни належать готелю** — гість ними користується, але не перебудовує (код належить root, `app` його лише читає);
- **для своїх речей є сейф** — його можна відчинити й наповнити (том `/data` належить `app`);
- **гість виїжджає — номер прибирають**, а речі з камери схову лишаються, і наступного разу він їх забере (контейнер видалено — том лишився);
- **ключ від номера видають на рецепції при заселенні**, а не вшивають у двері (секрети — при запуску, `--env-file`);
- **«набери 0» з номера — це рецепція цього готелю**, а не твоя квартира (`localhost` у контейнері — сам контейнер).

## Зміна: `Dockerfile` кроку 10 { #dockerfile }

```dockerfile title="Dockerfile"
FROM python:3.12-slim

# Python у контейнері: .pyc не пишемо (файлова система образу — лише для читання користувачем app),
# stdout без буфера (print одразу в `docker logs`), pip без перевірки нової версії й без попередження
# «pip від root» (у контейнері це нормально: окремого системного Python, який можна зламати, тут немає).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. Користувач без root: зламаний процес не отримає root у контейнері.
#    Фіксований UID — щоб права на томі збігались між перезбираннями й машинами.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data && chown app /data

COPY . .

USER app

# SQLite за замовчуванням — на томі /data (у /app користувач app писати не може, і дані б зникли разом
# з контейнером). PostgreSQL і Redis — через змінні середовища під час запуску, не в образі.
ENV DATABASE_URL=sqlite+aiosqlite:////data/news_hub.db

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4)"]

CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]
```

`HEALTHCHECK` і `CMD` — у [розділі 4](health_shutdown.md). Що змінилось порівняно зі стартовим `Dockerfile`:

| Було | Стало | Чому |
|---|---|---|
| `adduser … appuser` (UID — який випаде) | `useradd --uid 10001 … app` | фіксований UID: права на томі однакові після перезбирання й на іншій машині |
| користувач створений після `COPY . .` | те саме, власник коду — root | `app` не може змінити код застосунку, навіть якщо процес зламали |
| база — `news_hub.db` у `/app` (поточна папка) | `DATABASE_URL=…////data/news_hub.db`, `/data` належить `app` | у `/app` користувач без root писати не може; дані — на томі, а не в контейнері |
| — | `PYTHONUNBUFFERED=1` | `print` і журнал одразу в `docker logs`, а не блоками |
| — | `PYTHONDONTWRITEBYTECODE=1` | `.pyc` не пишуться: `/app` лише для читання, та й файлова система контейнера тимчасова |
| — | `PIP_DISABLE_PIP_VERSION_CHECK`, `PIP_ROOT_USER_ACTION` | pip не ходить у мережу по нову версію й не попереджає «від root» під час збірки |
| — | `EXPOSE 8000` | документація: який порт слухає застосунок; порт відкриває лише `-p` при запуску |
| `--workers 4` | один процес; `WEB_CONCURRENCY` за потреби | [розділ 4](health_shutdown.md#workers) |

??? question "Подумай: навіщо `USER app` стоїть **після** `COPY . .`, а не одразу після `useradd`?"
    `USER` змінює користувача для всіх **наступних** `RUN` і для запуску контейнера. Якби він стояв раніше, `RUN pip install` чи `mkdir /data && chown app /data` виконувались би вже від `app` і впали б з `Permission denied`. (`COPY`, до речі, і після `USER` створює файли з власником root, якщо не вказати `--chown`.)

    Тож `USER app` наприкінці означає: **збирання** — від root (встановити пакети, створити `/data`), а **робота** — від `app`. Збирати можна з правами, працювати — без них.

Чотири слеші в `sqlite+aiosqlite:////data/news_hub.db`: три — частина схеми URL (`sqlite:///`), четвертий — початок абсолютного шляху `/data/…`. З трьома слешами шлях був би відносним (`data/news_hub.db` у `/app`).

## Результат: хто працює в контейнері { #user }

```text
$ docker run --rm news_hub:10 whoami
app
$ docker run --rm news_hub:10 id
uid=10001(app) gid=10001(app) groups=10001(app)
$ docker run --rm news_hub:10 ls -ld /app /app/news_hub/api.py /data
drwxr-xr-x 1 root root   4096 Dec 16 11:15 /app
-rw-r--r-- 1 root root 154862 Dec 16 08:20 /app/news_hub/api.py
drwxr-xr-x 2 app  root   4096 Dec 16 11:16 /data
$ docker run --rm news_hub:10 touch /app/news_hub/api.py
touch: cannot touch '/app/news_hub/api.py': Permission denied
$ docker run --rm news_hub:10 touch /app/news_hub.db
touch: cannot touch '/app/news_hub.db': Permission denied
$ docker run --rm news_hub:10 touch /data/probe          # exit 0
```

Код належить root і доступний `app` лише для читання; писати можна тільки в `/data`. Тому `DATABASE_URL` за замовчуванням і вказує туди: з базою в `/app` застосунок просто не зміг би створити файл.

??? question "Подумай: навіщо цей захист, якщо зловмисник, який зламав процес, і так «всередині»?"
    «Всередині процесу» — не те саме, що «власник усього». Якщо через вразливість у бібліотеці хтось змусить процес виконати свій код, то від root він міг би непомітно переписати `api.py` (наприклад, додати пересилання токенів собі) — і ця зміна жила б до перезапуску. Від `app` він цього не зробить: код лише для читання. Захист не робить злам неможливим, але робить його **меншим**.

!!! warning "Права файлів беруться з контексту збірки"
    `COPY` переносить права файлів такими, як вони лежать у папці. Якщо зібрати образ з диска Windows у WSL (`/mnt/c/…`), усі файли там мають права `777`, і в образі вийде:

    ```text
    $ docker run --rm news_hub:10 ls -l /app/news_hub/api.py
    -rwxrwxrwx 1 root root … /app/news_hub/api.py
    $ docker run --rm news_hub:10 touch /app/news_hub/api.py   # exit 0 — app може переписати код
    ```

    Власник — root, але писати може будь-хто. Тест `test_runs_as_non_root_and_cannot_change_code` це ловить: запущений з `/mnt/c/…`, `pytest -m docker` дав `1 failed, 5 passed`, а з копії проєкту у файловій системі Linux — `6 passed`. У WSL збирай з копії в Linux-папці (`git clone` у `~/…`); у CI образ збирається з чистого `git checkout`, де права звичайні (`644`).

## Том: дані переживають контейнер { #volume }

Схема бази — окремим контейнером з того самого образу, на томі `news_data`:

```text
$ docker run --rm -v news_data:/data news_hub:10 alembic upgrade head
INFO  [alembic.runtime.migration] Context impl SQLiteImpl.
INFO  [alembic.runtime.migration] Will assume non-transactional DDL.
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
```

??? question "Подумай: чому міграції — окремим контейнером, а не першим рядком у `lifespan` застосунку?"
    Бо це окрема дія з окремим життєвим циклом. Якщо запустити два контейнери API (крок 11), обидва одночасно почнуть міграцію тієї самої бази. Якщо міграція впаде, застосунок не стартує, і невідомо, в якому стані лишилась схема. Окремий контейнер — одна людина чи один крок у Compose, який виконується **один раз**, завершується з кодом 0 або 1, і лише потім стартує API. Образ той самий — команда інша.

Контейнер з міграцією завершився й видалився (`--rm`), а таблиці лишились у томі. `-v news_data:/data` — іменований том: Docker створює його сам при першому використанні.

Збираємо новини (токен адміна — як у [кроці 8](../08_security/index.md)), видаляємо контейнер API, запускаємо новий:

```text
$ curl -X POST localhost:8000/api/scrape -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"source": "snapshot"}'
{"source":"snapshot","mode":"async","total_time":0.0,"pages":[],"news_found":168,"news_valid":168,"news_saved":168,"news_total":168,"rejected":[]}
$ curl localhost:8000/api/news/count
{"count":168}
$ docker rm -f api
$ docker run -d --name api … -v news_data:/data … news_hub:10
$ curl localhost:8000/api/news/count
{"count":168}
```

У томі тепер `news_hub.db` (192 512 байтів) і журнал SQLite `news_hub.db-journal`; власник обох — `app`. Файл бази належить `app` (UID 10001). Саме тому UID фіксований: нова версія образу з тим самим UID відкриє той самий файл.

## `localhost` у контейнері — це сам контейнер { #localhost }

Запускаємо API, а Redis працює окремо — «на `localhost`», як у [кроці 4](../04_middleware_redis/index.md):

```text
$ docker run -d --name api -p 8000:8000 -v news_data:/data news_hub:10
$ curl localhost:8000/health
{"status":"ok"} 200
$ curl localhost:8000/health/ready
{"status":"unavailable","checks":{"database":"ok","redis":"ConnectionError"}} 503
$ docker logs api
… WARNING news_hub: readiness: Redis недоступний: Error 111 connecting to localhost:6379. Connection refused.
… INFO news_hub: … GET /health/ready → 503 8.1 ms
```

??? question "Подумай: API стартував і `/health` відповів `200`, хоча Redis недоступний. Чому застосунок не впав одразу, як із неправильним `ADMIN_PASSWORD_HASH`?"
    Бо клієнт Redis з'єднується **ліниво**: у `lifespan` ([крок 4](../04_middleware_redis/index.md)) лише створюється об'єкт клієнта в `app.state`, а TCP-з'єднання відкривається при першій команді. Тому старт проходить, і про відсутній Redis дізнається лише запит, якому він потрібен. Для `ADMIN_PASSWORD_HASH` навпаки — його перевіряє код старту (fail fast, крок 8). Саме для таких «тихих» поломок і є `/health/ready` ([розділ 4](health_shutdown.md#ready)).

У контейнера своя мережа: `localhost` — це він сам, а Redis там немає. Контейнери бачать одне одного за **іменем** у спільній мережі:

```bash
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
```

```text
$ curl localhost:8000/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}} 200
```

`-p 8000:8000` відкриває порт контейнера для твого комп'ютера: ліворуч — порт комп'ютера, праворуч — контейнера. Саме тому uvicorn слухає `0.0.0.0`, а не `127.0.0.1`: на `127.0.0.1` всередині контейнера до нього не достукався б ніхто ззовні — ні через `-p`, ні з іншого контейнера.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    DF["Dockerfile<br>+ .dockerignore"]
    IMG["образ news_hub:10<br>python + залежності + код"]
    ENVF[".env<br>секрети — не в образі"]
    subgraph HOST ["твій комп'ютер"]
        C["curl / браузер<br>localhost:8000"]
        subgraph NET ["мережа news"]
            API["контейнер api<br>uvicorn, користувач app"]
            MIG["контейнер міграції<br>alembic upgrade head"]
            RED["контейнер redis"]
        end
        VOL[("том news_data<br>/data/news_hub.db")]
    end
    DF -- "docker build" --> IMG
    IMG -- "docker run" --> API
    IMG -- "docker run --rm" --> MIG
    ENVF -- "--env-file" --> API
    C -- "-p 8000:8000" --> API
    API -- "redis://redis:6379" --> RED
    API --> VOL
    MIG --> VOL

    class DF,ENVF warning
    class IMG decision
    class API,MIG step
    class RED,VOL,C success
```

| Що | Де живе | Коли змінюється |
|---|---|---|
| Python, бібліотеки, код | образ | при збиранні нової версії |
| налаштування й секрети | змінні середовища (`-e`, `--env-file`) | при запуску; той самий образ — у тестах і на сервері |
| дані | том | під час роботи; переживають контейнер і нову версію образу |

## `--env-file` бере значення буквально { #env-file }

`python -m news_hub.security` з [кроку 8](../08_security/index.md) друкує рядки для `export` у shell — з одинарними лапками, бо в bcrypt-хеші є `$`. `docker run --env-file` лапок не знімає:

```text
$ cat .env
ADMIN_PASSWORD_HASH='$2b$12$ef/LlazLBMrY…'
JWT_SECRET='NbqY16cXL0q5cYJOCDRUzTlB9tV0…'
$ docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
$ docker ps -a
NAMES     STATUS
api       Exited (3) 1 second ago
$ docker logs api
RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш ($2b$…), а не пароль; згенеруй: python -m news_hub.security

ERROR:    Application startup failed. Exiting.
```

??? question "Подумай: чому ті самі рядки з лапками працюють з `export` у терміналі?"
    Бо лапки знімає **shell**: `export X='$2b$…'` записує в змінну `$2b$…` без лапок, а одинарні лапки ще й не дають shell підставити `$2b` як змінну. `docker run --env-file` — не shell: він читає рядок `X=…` і бере все після `=` буквально.

Значення змінної — `'$2b$12$…'` разом з лапками, а це вже не bcrypt-хеш. Добре, що застосунок **впав одразу** (fail fast, крок 8), а не мовчки працював без адмінки.

Тому в кроці 10 у `security.py` з'явилась опція `--env-file` — рядки без лапок:

```python title="news_hub/security.py (фрагмент)"
def env_lines(password: str, quoted: bool = True) -> list[str]:
    """Рядки ADMIN_PASSWORD_HASH і JWT_SECRET.

    quoted=True — для `export` у shell і `.env` Compose: у хеші є `$`, одинарні лапки не дають його підставити.
    quoted=False — для `docker run --env-file` (крок 10): там значення береться буквально, разом з лапками,
    і хеш у лапках уже не хеш — застосунок не стартує.
    """
    q = "'" if quoted else ""
    return [f"ADMIN_PASSWORD_HASH={q}{hash_password(password)}{q}", f"JWT_SECRET={q}{secrets.token_urlsafe(48)}{q}"]
```

Генерувати можна й у самому образі — Python з бібліотеками вже там:

```text
$ docker run --rm -it news_hub:10 python -m news_hub.security --env-file
Пароль адміністратора:
ADMIN_PASSWORD_HASH=$2b$12$.pEbfXfaQEytBeJz0Jvgzum…
JWT_SECRET=2nzDsOgDUB7bRD16J8vcGHaQwWnMb7lBn-dN0IS…
```

З цими рядками в `.env`:

```text
$ docker ps
NAMES     STATUS
api       Up 3 seconds (health: starting)
$ curl localhost:8000/health/ready
{"status":"ok","checks":{"database":"ok","redis":"ok"}} 200
```

Тест `test_env_lines_give_a_working_hash` перевіряє обидва варіанти: з лапками `load_admin_settings` падає з `bcrypt`, без лапок — дає робочі налаштування. Compose у [кроці 11](../11_compose_deploy/index.md) читає `.env` інакше: там лапки знімаються.

## Куди що класти { #how-to-choose }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    Q0["нове значення<br>чи файл"]
    Q1{"секрет?<br>ключ, пароль, токен"}
    Q2{"однакове для всіх<br>запусків цієї версії?"}
    Q3{"змінюється під час<br>роботи застосунку?"}
    A1["змінна середовища<br>при запуску: --env-file / secrets"]
    A2["в образ: ENV / COPY<br>у Dockerfile"]
    A3["том: -v name:/data"]
    A4["змінна середовища<br>при запуску: -e"]
    X["ніколи: ENV у Dockerfile,<br>COPY .env"]

    Q0 --> Q1
    Q1 -- "так" --> A1
    A1 -.-> X
    Q1 -- "ні" --> Q3
    Q3 -- "так" --> A3
    Q3 -- "ні" --> Q2
    Q2 -- "так" --> A2
    Q2 -- "ні" --> A4

    class Q0 step
    class Q1,Q2,Q3 decision
    class A1,A2,A3,A4 success
    class X error
```

Приклади з News Hub: `GEMINI_API_KEY`, `BOT_TOKEN`, `JWT_SECRET` → при запуску (секрет); `data/rbc_news_snapshot.json`, `migrations/` → в образ; `news_hub.db` → том; `REDIS_URL`, `WEB_CONCURRENCY`, `SCRAPE_INTERVAL_MINUTES` → `-e` (на ноутбуці й на сервері різні). `DATABASE_URL` в образі — лише значення за замовчуванням; `-e DATABASE_URL=postgresql+asyncpg://…` його перекриває.

## Правило { #rule }

!!! tip "Правило"
    Контейнер працює від користувача без root з фіксованим UID; код належить root, писати можна лише в том з даними. Налаштування й секрети — змінними середовища при запуску, ніколи в образі. Інші контейнери — за іменем у спільній мережі, бо `localhost` у контейнері — це він сам; сервер слухає `0.0.0.0`.

## Підсумок { #summary }

1. **Не root, фіксований UID.** `useradd --uid 10001`, `USER app`; код належить root — `app` його лише читає.
2. **Дані — на томі.** `/data` належить `app`; `DATABASE_URL` за замовчуванням туди; контейнер можна видаляти, том — лишається.
3. **Міграції — окремим контейнером** з того самого образу, до старту API.
4. **`localhost` у контейнері — сам контейнер.** Сусідів — за іменем у спільній мережі; сервер слухає `0.0.0.0`; `-p` — для твого комп'ютера.
5. **Секрети — при запуску.** `--env-file` бере значення буквально: без лапок (`python -m news_hub.security --env-file`).
6. **Права файлів ідуть з контексту.** Збирай з файлової системи Linux, а не з `/mnt/c`.

## Довідка { #reference }

| Команда | Що робить |
|---|---|
| `docker run --rm <образ> id` | від якого користувача працює образ |
| `-v news_data:/data` | іменований том `news_data` у папці `/data` контейнера |
| `docker network create news`, `--network news` | спільна мережа: контейнери бачать одне одного за іменем |
| `-p 8000:8000` | порт комп'ютера → порт контейнера |
| `-e KEY=value`, `--env-file .env` | змінні середовища при запуску |
| `docker volume rm news_data` | видалити том разом з даними |

## Перевір себе { #check }

1. Ти перезібрав образ і випадково змінив UID користувача на 10002. Що станеться з наявною базою в томі?
2. Чому `DATABASE_URL` в образі — не секрет, а `JWT_SECRET` — секрет?
3. API в контейнері, PostgreSQL — на твоєму комп'ютері (не в Docker). Яку адресу бази передаси в `DATABASE_URL`?

??? success "Відповіді"

    1. Файл `news_hub.db` належить UID 10001, а процес — 10002: права `rw-r--r--` дають йому лише читання, і перший запис упаде з помилкою SQLite. Тому UID фіксований.
    2. `sqlite+aiosqlite:////data/news_hub.db` — шлях усередині контейнера, однаковий для всіх і без пароля. `JWT_SECRET` дає право підписувати токени адміна: хто його бачив, той адмін.
    3. Не `localhost` (це сам контейнер), а `host.docker.internal` — ім'я твого комп'ютера зсередини контейнера (на Linux — з `--add-host host.docker.internal:host-gateway`), як у [розібраному прикладі](checkpoint.md#worked-example).

**Далі:** [Docker healthcheck без curl і коректна зупинка](health_shutdown.md) — як Docker дізнається, що застосунок живий, і як зупинити його без втрат.

**Офіційна документація:** [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) — `USER`, `CMD`, `HEALTHCHECK`; [Settings and Environment Variables](https://fastapi.tiangolo.com/uk/advanced/settings/) — налаштування через Pydantic.
