---
title: "Завдання з Docker для Python: збери й полагодь образ"
description: "Практика Docker на Python-проєкті: перевірка образу, чекліст, типові помилки, бот з того самого образу, перехід на Python 3.13 і пошук помилки."
---

# Завдання з Docker для Python: збери й полагодь образ

**Коротко.** Щоб закріпити Docker, збери образ і перевір, що в ньому немає `.env` і тестів, а процес працює не від root. Потім запусти з того самого образу Telegram-бота, перейди на новішу версію Python і знайди помилку в чужому `Dockerfile`.

## Перевір, що крок робочий { #check }

З папки `steps/10_docker`:

```text
$ pip install -r requirements-dev.txt
$ pytest -q -p no:cacheprovider
........................................................................ [ 11%]
…
..............................                                           [100%]
606 passed, 8 deselected in 42.19s
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Порівняно з кроком 9 (600 тестів) додалось 6: три для `/health/ready` (`tests/integration/test_health.py`), два для `env_lines` — з лапками й без, і `test_redis_down_readiness_still_reports_it`: Redis недоступний — стрічка `200` з бази, а `/health/ready` чесно `503`. `8 deselected` — 2 тести `llm` і 6 тестів `docker`: `pytest.ini` вимикає їх за замовчуванням (`addopts = -m "not llm and not docker"`).

Образ — теж код, і його перевіряють тестами:

```text
$ pytest -m docker -q -p no:cacheprovider
......                                                                   [100%]
6 passed, 608 deselected in 29.93s
```

Цей запуск — з копії проєкту у файловій системі Linux (див. попередження нижче).

`tests/docker/test_image.py` збирає образ з копії проєкту, куди навмисно покладено те, що в образ потрапити не має права: `.env` з «секретом», `.venv`, файл бази, `__pycache__` у `news_hub/`. Далі — справжні `docker run` і `docker stop`. Без Docker тести пропускаються (`skipif`, «немає Docker»).

| Тест | Що перевіряє |
|---|---|
| `test_local_files_are_not_in_the_image` | `.env`, `.venv`, `tests`, `news_hub.db`, `requirements-dev.txt` немає в `/app`; `__pycache__` і `*.pyc` — ні в корені, ні в підпапках; «секрету» немає в `docker history --no-trunc` |
| `test_dev_dependencies_are_not_installed` | `import pytest` / `mypy` / `fakeredis` в образі падає |
| `test_runs_as_non_root_and_cannot_change_code` | UID 10001; `touch /app/news_hub/api.py` не вдається, `touch /data/probe` — вдається |
| `test_healthcheck_reports_healthy` | статус контейнера стає `healthy` (з `--health-interval=1s`) |
| `test_docker_stop_is_graceful` | `docker stop -t 10` — менше 8 с, код 0, `Application shutdown complete` у журналі |
| `test_migrations_run_on_a_volume` | `alembic upgrade head` у контейнері на томі → `alembic current` показує `(head)` |

Кожна поломка `Dockerfile` — shell-форма `CMD`, без `USER app`, без `.env` у `.dockerignore`, `HEALTHCHECK` на інший порт — червонить принаймні один тест.

!!! warning "Збірка з диска Windows у WSL"
    Запущені з `/mnt/c/…` тести образу дали `1 failed, 5 passed in 95.50s`: впав `test_runs_as_non_root_and_cannot_change_code`, бо файли на цьому диску мають права `777`, і `COPY` переносить їх в образ ([докладніше](user_data_env.md#user)). З `git clone` у файлову систему Linux — `6 passed`.

## Чекліст { #checklist }

- [ ] `docker build -t news_hub:10 .` збирається; `docker images news_hub:10` — сотні МБ, а не гігабайти.
- [ ] `docker run --rm news_hub:10 ls -A /app` — лише `alembic.ini`, `data`, `migrations`, `news_hub`, `pyproject.toml`, `requirements.txt`.
- [ ] Після зміни одного `.py` перезбирання — секунди, усі кроки до `COPY . .` — `CACHED`.
- [ ] `docker run --rm news_hub:10 whoami` → `app`; `touch /app/news_hub/api.py` → `Permission denied`.
- [ ] Новини, зібрані в одному контейнері, видно в новому контейнері з тим самим томом.
- [ ] Без мережі `news` `/health/ready` → `503` з `"redis":"ConnectionError"`, а `/health` → `200`.
- [ ] `docker ps` показує `(healthy)`.
- [ ] `docker stop -t 10 api` — 1–2 с, `ExitCode` 0, у журналі `Application shutdown complete`.
- [ ] `pytest -m docker` — `6 passed`.

## Типові помилки { #mistakes }

| Симптом | Причина | Що зробити |
|---|---|---|
| `docker run … cat /app/.env` показує ключі | `.env` не в `.dockerignore` | додати `.env` і `.env.*`; перезібрати; ключі, що вже потрапили в образ, — замінити |
| образ на гігабайт, `COPY . .` — сотні МБ | у контекст потрапив `.venv` | `.venv/` у `.dockerignore` |
| `__pycache__` в образі, хоча він в `.dockerignore` | шаблон `__pycache__` — лише в корені контексту | `**/__pycache__`, `**/*.py[cod]` |
| перезбирання щоразу ставить усі залежності | `COPY . .` перед `pip install` | спершу `COPY requirements.txt .` + `pip install`, потім `COPY . .` |
| `(sqlite3.OperationalError) unable to open database file` при `alembic upgrade head` | база в `/app`, а `app` там писати не може | `DATABASE_URL` на `/data` і `-v news_data:/data` |
| `/health/ready` → `"redis":"ConnectionError"`, у журналі `connecting to localhost:6379` | `localhost` у контейнері — сам контейнер | `--network news` і `REDIS_URL=redis://redis:6379/0` |
| `curl localhost:8000` з комп'ютера — `Connection refused` | немає `-p 8000:8000` або uvicorn слухає `127.0.0.1` | `-p 8000:8000`; `--host 0.0.0.0` (у `CMD` кроку вже так) |
| `Exited (3)`, `RuntimeError: ADMIN_PASSWORD_HASH — bcrypt-хеш …` | у `--env-file` значення в лапках | `python -m news_hub.security --env-file` — рядки без лапок |
| `docker stop` триває 10 с, `exit 137` | shell-форма `CMD`: `SIGTERM` отримує `/bin/sh` | exec-форма: `CMD ["uvicorn", …]` |
| `exit 137` за 1–2 с, хоча в журналі `Finished server process` | на машині менший час очікування `docker stop` | `docker stop -t 10`; перевір `docker inspect -f '{{.Config.StopTimeout}}'` |
| `test_runs_as_non_root_and_cannot_change_code` червоний у WSL | файли з `/mnt/c` мають права `777` | збирати з копії в Linux-папці |
| бот у контейнері відповідає «😕 Щось пішло не так», у журналі `connecting to redis:6379. Name or service not known` | контейнер бота не в мережі `news` | `--network news` |
| бот у контейнері не дістає API | `API_URL` не задано або вказує на `localhost` | `-e API_URL=http://api:8000` (ім'я контейнера API) |

## Практика { #practice }

### Розібраний приклад: бот з того самого образу { #worked-example }

Задача: запустити Telegram-бота в режимі polling ([крок 9](../09_telegram_bot/polling_webhook.md#polling)) у контейнері. Без справжнього Telegram — проти двійника Telegram Bot API на своєму комп'ютері, з навчальним токеном `123456:TEST-TOKEN`.

Перш ніж писати команду, пригадай, з ким розмовляє бот у кроці 9:

- з **Telegram** (тут — двійник) — по HTTP, щоб отримувати повідомлення й відповідати;
- з **API News Hub** — бот лише клієнт API ([крок 9](../09_telegram_bot/bot_structure.md#client)): новини він бере через `GET /api/events`, а не з бази;
- з **Redis** — rate limit і стан діалогів (FSM).

Кожен з трьох має бути досяжний **з контейнера бота**. Звідси й план:

1. **Новий образ не потрібен.** Бот — інший процес того самого застосунку: перевизначаємо команду після імені образу.
2. **API і Redis — за іменем у мережі `news`**: `API_URL=http://api:8000`, `REDIS_URL=redis://redis:6379/0`.
3. **Двійник — на комп'ютері.** Ім'я комп'ютера зсередини контейнера — `host.docker.internal`; двійник має слухати `0.0.0.0`, а не лише `127.0.0.1`.
4. **Ключ підпису токенів** — той самий `.env`, що в API: бот підписує запити токеном з роллю `bot`, а API перевіряє підпис тим самим `JWT_SECRET`.

??? question "Подумай: чому б не дати боту `DATABASE_URL` і том `news_data`, як API, — хай читає новини просто з бази?"
    Бо в кроці 9 бот — **клієнт API**, він бази не торкається взагалі. Усі правила (хто що може бачити, rate limit, формат новин) живуть в API, і бот отримує їх разом з відповіддю. Якби бот читав базу напряму, ці правила довелося б дублювати. До того ж два процеси, що пишуть в один файл SQLite, заважають одне одному. Тому боту потрібна лише адреса API.

```bash
python -m tests.telegram_twin --host 0.0.0.0 --port 18081     # «Telegram» на твоєму комп'ютері

docker run -d --name bot --network news \
    --add-host host.docker.internal:host-gateway \
    -e REDIS_URL=redis://redis:6379/0 -e API_URL=http://api:8000 \
    -e BOT_TOKEN=123456:TEST-TOKEN -e TELEGRAM_API_URL=http://host.docker.internal:18081 \
    --env-file .env news_hub:10 python -m news_hub.bot

curl -X POST localhost:18081/_twin/say -d '{"text": "/news 3", "chat_id": 1001}'
curl 'localhost:18081/_twin/sent?chat_id=1001'
```

(Порт 18081 — лише тому, що 8081 на машині, де робились виміри, був зайнятий. Контейнери `api` і `redis` запущено, як у [розділі 3](user_data_env.md#localhost).)

```text
$ curl -X POST localhost:18081/_twin/say -d '{"text": "/news 3", "chat_id": 1001}'
{"mode": "polling", "queued": 1}
$ docker logs bot
2026-12-16 11:22:52,854 INFO aiogram.dispatcher: Start polling
2026-12-16 11:22:52,856 INFO aiogram.dispatcher: Run polling for bot @news_hub_bot id=123456 - 'news_hub'
2026-12-16 11:22:56,919 INFO httpx: HTTP Request: GET http://api:8000/api/events?skip=0&limit=4&lang=uk "HTTP/1.1 200 OK"
2026-12-16 11:22:56,939 INFO httpx: HTTP Request: GET http://api:8000/api/news/stats "HTTP/1.1 200 OK"
2026-12-16 11:22:56,950 INFO aiogram.event: Update id=1 is handled. Duration 67 ms by bot id=123456

відповідь бота (з /_twin/sent, початок):
📰 <b>Свіжі новини</b> · 1–3

<b>1.</b> <b><a href="https://www.rbc.ua/rus/news/skilki-koshtue-gurtozhitok-2025-tsini-universitetah-1753704354.html">Скільки коштує гуртожиток у 2025: ціни в університетах Києва, Львова та Харкова</a></b>
<i>rbc.ua · 4 хв тому</i>
…
```

Журнал показує весь шлях: двійник віддав update → бот спитав API **за іменем** `api` (`GET http://api:8000/api/events?…`) → відповів у «Telegram». Новини — ті 168, що зібрав API ([розділ 3](user_data_env.md#volume)).

Три деталі, кожна — з цього кроку:

- `host.docker.internal` — ім'я твого комп'ютера зсередини контейнера (`localhost` був би сам контейнер). На Linux його додає `--add-host …:host-gateway`, Docker Desktop — сам;
- двійник слухає `0.0.0.0`: на `127.0.0.1` його бачить лише сам комп'ютер. Для цього в кроці 10 у двійника з'явилась опція `--host`;
- `api` і `redis` — імена контейнерів у мережі `news`; поза нею їх не існує.

### Зміни приклад { #modify }

1. Запусти бота **без** `--network news`. Що покаже `docker logs bot`, коли прийде `/start`, і що отримає користувач?
2. Запусти API з `-e WEB_CONCURRENCY=2`. Скільки процесів покаже `docker top api`?

??? success "Що покаже запуск"

    1. Бот стартує: до «Telegram» він ходить через `host.docker.internal`, а не через мережу `news`. Але на повідомлення в журналі:

        ```text
        socket.gaierror: [Errno -2] Name or service not known

        The above exception was the direct cause of the following exception:

        redis.exceptions.ConnectionError: Error -2 connecting to redis:6379. Name or service not known.
        2026-12-16 11:23:19,647 INFO aiogram.event: Update id=3 is handled. Duration 3523 ms by bot id=123456
        ```

        а двійник отримав одну відповідь: `😕 Щось пішло не так. Спробуй ще раз трохи пізніше.` Ім'я `redis` відоме лише в мережі `news`. Помилку перехопив обробник помилок бота ([крок 9](../09_telegram_bot/bot_structure.md#errors)): користувач отримав людську відповідь, а не тишу, а подробиці — у журналі.
    2. Чотири процеси Python: головний uvicorn, `multiprocessing.resource_tracker` і два worker (`spawn_main`). Пам'ять — 561.8 МіБ проти 271.8 МіБ з одним процесом: кожен worker імпортує всі бібліотеки ([виміри](health_shutdown.md#workers)).

### Спробуй самостійно: образ на Python 3.13 { #python-313 }

Зроби версію Python параметром збірки:

```dockerfile
ARG PYTHON_VERSION=3.12
FROM python:${PYTHON_VERSION}-slim
```

**Критерії перевірки:**

- `docker build --build-arg PYTHON_VERSION=3.13 -t news_hub:10-py313 .` збирається;
- `docker run --rm news_hub:10-py313 python --version` → `Python 3.13.…`;
- `pytest -m docker` зелений для обох образів: фікстура `image` у `tests/docker/test_image.py` може брати версію зі змінної середовища й передавати `--build-arg`.

У [кроці 12](../12_ci_cd/index.md) CI проганяє тести на двох версіях Python матрицею; образ там збирається один — на `python:3.12-slim`. Цей параметр — шлях до того, щоб збирати матрицею й образ.

### Знайди помилку { #find-bug }

Dockerfile працює: образ збирається, `curl /health` відповідає `{"status":"ok"}`. Але в ньому три проблеми.

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir -r requirements.txt
RUN useradd --uid 10001 app
USER app
ENV GEMINI_API_KEY=AIzaSyD-book-demo-key-not-real-0000000
CMD uvicorn news_hub.api:app --host 0.0.0.0 --port 8000
```

Вивід:

```text
$ echo "# fb" >> news_hub/models.py && time docker build -q -t findbug .
real    0m34.137s

$ docker history findbug --no-trunc --format '{{.CreatedBy}}' | grep GEMINI
ENV GEMINI_API_KEY=AIzaSyD-book-demo-key-not-real-0000000

$ time docker stop -t 10 fb
real    0m10.321s
$ docker inspect -f '{{.State.ExitCode}}' fb
137
```

??? success "Відповідь"

    1. **`COPY . .` перед `pip install`.** Зміна будь-якого файлу інвалідує шар залежностей — 34 с на кожне перезбирання замість 1.3 с. Спершу `COPY requirements.txt .` і `pip install`, потім `COPY . .` ([Docker кеш: чому pip install щоразу заново](layers_cache.md)).
    2. **Ключ в образі.** `ENV` у Dockerfile записується в метадані образу: `docker history` і `docker inspect` покажуть його кожному, хто має образ. Ключ — при запуску: `--env-file .env` чи `-e`, а в Compose — `env_file` / secrets.
    3. **Shell-форма `CMD`.** PID 1 — `/bin/sh`, він не передає `SIGTERM` uvicorn: `docker stop` чекає 10 с і вбиває (`137`), `lifespan` не виконується. Exec-форма: `CMD ["uvicorn", "news_hub.api:app", "--host", "0.0.0.0", "--port", "8000"]`.

    Бонус: без `.dockerignore` у `COPY . .` потрапить і `.env`, і `.venv`; без `ENV DATABASE_URL=…/data/…` SQLite спробує писати в `/app`, де `app` не має прав.

    `curl /health` нічого з цього не показує: усі проблеми — не в тому, **чи** працює застосунок, а в тому, як його збирають, що в ньому лежить і як він зупиняється. Тому образ перевіряють окремими тестами (`tests/docker/`).

## Підсумок { #summary }

| Поняття | Що запам'ятати |
|---|---|
| образ / контейнер | рецепт і знімок / запущений процес; один образ — багато контейнерів і ролей (API, міграції, бот) |
| контекст і `.dockerignore` | в образ — лише потрібне для роботи; `.env`, `.venv`, тести, бази — ні; шаблони від кореня, `**/` — у будь-якій папці |
| `requirements.txt` / `requirements-dev.txt` | залежності роботи — в образ; pytest, mypy, fakeredis — лише локально й у CI |
| шари й кеш | від рідкісних змін до частих: базовий образ → залежності → код |
| секрети | лише при запуску; `ENV` у Dockerfile і `COPY .env` видно в образі назавжди |
| користувач | не root, фіксований UID 10001; код належить root, дані — користувачу |
| дані | том `/data`; контейнер можна видаляти будь-коли |
| мережа | `localhost` — сам контейнер; інші — за іменем у спільній мережі; слухати `0.0.0.0`; `-p` — для комп'ютера |
| `--env-file` | значення буквально, разом з лапками; `python -m news_hub.security --env-file` |
| здоров'я | `/health` — живий (`HEALTHCHECK`), `/health/ready` — готовий (база, Redis), `503` |
| зупинка | exec-форма `CMD`: PID 1 — застосунок, `SIGTERM` → `lifespan` → exit 0; shell-форма → 10 с і 137 |
| процеси | один на контейнер; більше — `WEB_CONCURRENCY` або кількість контейнерів |

## Самоперевірка { #self-check }

1. Чому `RUN rm .env` після `COPY . .` не прибирає секрет з образу?
2. Змінився лише `requirements.txt`. Які шари перезберуться, а які — з кешу?
3. Навіщо `/data` окремо, якщо контейнер і так має свою файлову систему?
4. Чим `/health` відрізняється від `/health/ready` і чому `HEALTHCHECK` питає саме `/health`?
5. Що означає код виходу 137 і як його уникнути?
6. Чому uvicorn у контейнері слухає `0.0.0.0`?
7. Чому `.env` з рядками `ADMIN_PASSWORD_HASH='$2b$…'` працює з `export`, але не з `docker run --env-file`?

??? success "Відповіді"

    1. Образ — стос шарів. `COPY` створив шар з `.env`, `RUN rm` — новий шар, де файлу немає, але попередній шар лишився в образі й дістається `docker save`.
    2. `FROM`, `ENV`, `WORKDIR` — з кешу; `COPY requirements.txt`, `RUN pip install` і все після них (`useradd`, `COPY . .`) — заново, бо попередній шар змінився.
    3. Файлова система контейнера зникає разом з ним, а в `/app` користувач `app` ще й писати не може. Том живе окремо: нова версія образу, новий контейнер — ті самі дані.
    4. `/health` — процес відповідає; `/health/ready` — ще й база з Redis доступні. Якби `HEALTHCHECK` питав про базу, падіння PostgreSQL робило б API «unhealthy» і (в оркестраторі) змушувало б його перезапускати — а перезапуск базу не полагодить.
    5. 128 + 9: процес убито `SIGKILL`, бо на `SIGTERM` за відведений час він не завершився. Найчастіше — shell-форма `CMD`: сигнал отримує `/bin/sh`, а не застосунок. Рідше — замалий час очікування `docker stop`.
    6. `127.0.0.1` усередині контейнера — сам контейнер; з'єднання ззовні (через `-p` чи з іншого контейнера) приходять на інший інтерфейс.
    7. Shell знімає лапки, і в змінній опиняється хеш. `--env-file` бере значення буквально: `'$2b$…'` з лапками — не bcrypt-хеш, `load_admin_settings` кидає `RuntimeError`, і застосунок не стартує (`Exited (3)`).

## Що далі { #next }

**Точка росту.** Образ однаковий скрізь, але щоб він запрацював, ти набрав чотири команди в правильному порядку: мережа, Redis, міграції, API. Помилка в порядку на сервері проявиться вже на живих людях. Хто пам'ятатиме цей порядок замість тебе?

[Крок 11. Docker Compose і деплой](../11_compose_deploy/index.md) — мережа, том, порядок запуску (спершу база, потім міграції, потім API, коли `/health/ready` відповідає) і nginx — в одному `docker-compose.yml`; PostgreSQL замість SQLite; деплой на сервер.

**Офіційна документація:** [FastAPI in Containers](https://fastapi.tiangolo.com/uk/deployment/docker/) — образ і команда запуску; [Dockerfile reference](https://docs.docker.com/reference/dockerfile/) — `USER`, `CMD`, `HEALTHCHECK`.
