---
title: "Docker для Python-проєкту: як зібрати образ FastAPI"
description: "Як запакувати готовий застосунок на FastAPI у Docker: що кладемо в образ, порядок шарів, користувач без root, дані й зупинка. Крок 10 агрегатора новин."
---

# Docker для Python-проєкту: як зібрати образ FastAPI

**Коротко.** Docker-образ містить застосунок разом із Python і бібліотеками, тому він однаково запускається на будь-якому сервері. З одного образу працюють і API, і міграції, і Telegram-бот, змінюється лише команда. Секрети й дані в образ не кладуть: їх передають під час запуску.

> **Код кроку:** [`steps/10_docker`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/10_docker).
>
> **Передумови:** [Крок 9. Telegram-бот](../09_telegram_bot/index.md) — є API з базою, Redis, аналізом LLM, адміном з JWT, Telegram-ботом і збирачем за розкладом.

## Де ми зараз { #where }

Після кроку 9 News Hub уміє все, що планували: збирає новини сам за розкладом, зберігає їх у базі, кешує в Redis, аналізує моделлю, пускає до запису лише адміна з токеном і відповідає в Telegram.

Фільтр працює: Дмитрова мама вже отримує дайджест замість нічних каналів, а Тарас просить додати до бота своїх друзів. Тепер фільтр має працювати щодня, а не лише тоді, коли в Дмитра увімкнений ноутбук.

Але запускається він «у мене на комп'ютері». Пригадай, що довелося зробити в [кроці 9](../09_telegram_bot/polling_webhook.md#polling-run), щоб побачити бота наживо: правильний Python, `.venv`, `pip install -r requirements.txt`, `export JWT_SECRET=… ADMIN_PASSWORD_HASH=… REDIS_URL=…`, `alembic upgrade head`, а потім три термінали з трьома процесами. На сервері, у колеги чи в CI все це треба повторити, і десь неодмінно виявиться інша версія Python чи бібліотеки.

??? question "Подумай: колега каже «у мене не працює». Які п'ять речей ти попросиш його перевірити, перш ніж шукати помилку в коді?"
    Версію Python (`python --version`), чи активовано `.venv`, чи встановлено ті самі версії бібліотек (`pip freeze`), чи задано всі змінні середовища, і чи накочено міграції (`alembic current`). Жодна з цих речей не є кодом News Hub, але кожна може його зламати.

    Docker прибирає перші три питання зовсім: Python і бібліотеки лежать в образі, однакові для всіх. Змінні середовища й міграції лишаються, але стають явними командами запуску.

## Проблема { #problem }

Потрібен **один рецепт**, з якого на будь-якій машині з Docker виходить той самий застосунок з тими самими бібліотеками. Цей рецепт — `Dockerfile`, а результат — **образ**. І образ має:

- не містити секретів: `.env` лежить у кожного локально, і в образ він потрапити не повинен;
- не містити зайвого: локального `.venv`, тестів, pytest і mypy;
- швидко перезбиратися після зміни одного `.py`;
- працювати не від root, а дані тримати поза контейнером, щоб вони пережили нову версію образу;
- казати, чи він живий і чи готовий приймати запити;
- зупинятися коректно: закрити з'єднання, а не бути вбитим через 10 секунд.

Почнемо з `Dockerfile` стартового шаблону бекенду, зберемо його над News Hub без змін і подивимось, що вийде. Потім виправимо крок за кроком.

## Ідея: контейнер для перевезення { #idea }

До 1950-х вантаж возили як завгодно: мішки, бочки, ящики різного розміру. У кожному порту докери перекладали їх вручну, і щоразу щось губилося чи билося. Потім придумали **стандартний сталевий контейнер**: що б не лежало всередині, зовні він однаковий. Кран, корабель і вантажівка не знають, що всередині, — вони вміють працювати з контейнером.

Docker робить те саме з програмами:

| Порт | Docker |
|---|---|
| опис, як завантажити контейнер | `Dockerfile` |
| запакований контейнер на складі | **образ** — Python, бібліотеки, код |
| контейнер на кораблі в дорозі | **контейнер** — запущений з образу процес |
| накладна з адресою, яку дають при відправці | змінні середовища (`-e`, `--env-file`): `REDIS_URL`, секрети |
| склад у порту призначення | **том** — дані живуть окремо від контейнера |

Головне: що всередині, вирішується **один раз** при збиранні. А куди і з якими налаштуваннями — при запуску.

## Що додаємо { #what }

| Що | Де | Розділ |
|---|---|---|
| `.dockerignore`; залежності роботи окремо від залежностей розробки | `.dockerignore`, `requirements.txt`, `requirements-dev.txt` | [.dockerignore для Python: приклад і менший образ](image_contents.md) |
| порядок інструкцій: залежності — окремим шаром, код — останнім | `Dockerfile` | [Docker кеш: чому pip install щоразу заново](layers_cache.md) |
| користувач `app` з UID 10001, SQLite на томі `/data`, `ENV` для Python; `--env-file` без лапок | `Dockerfile`, `news_hub/security.py` | [Docker non-root user: права на volume і змінні .env](user_data_env.md) |
| `/health` і `/health/ready`, `HEALTHCHECK`, `CMD` в exec-формі, один процес | `news_hub/api.py`, `Dockerfile` | [Docker healthcheck без curl і коректна зупинка](health_shutdown.md) |
| тести образу: вміст, користувач, healthcheck, `docker stop`, міграції на томі | `tests/docker/test_image.py`, `pytest.ini` | [Контрольна точка](checkpoint.md#check) |

## Архітектура: було → стало { #architecture }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph OLD ["крок 9: на твоєму комп'ютері"]
        direction LR
        V0["Python, .venv<br>pip install"] --> E0["export JWT_SECRET …<br>alembic upgrade head"] --> U0["uvicorn<br>news_hub.api:app"]
        U0 --> D0["news_hub.db<br>у папці проєкту"]
    end
    subgraph NEW ["крок 10: образ і контейнери"]
        direction LR
        DF["Dockerfile<br>+ .dockerignore"] -- "docker build" --> IMG["образ news_hub:10<br>Python + залежності + код"]
        IMG -- "docker run" --> API["контейнер api<br>uvicorn, користувач app"]
        IMG -- "docker run --rm" --> MIG["контейнер міграції<br>alembic upgrade head"]
        ENVF[".env<br>--env-file, не в образі"] --> API
        API --> VOL[("том news_data<br>/data/news_hub.db")]
        MIG --> VOL
        API -- "мережа news" --> RED["контейнер redis"]
    end
    OLD --> NEW

    class V0,E0,U0,D0 step
    class DF,ENVF warning
    class IMG decision
    class API,MIG step
    class VOL,RED success
```

- **Образ незмінний.** Python, бібліотеки й код збираються один раз і однакові всюди: на ноутбуці, в CI (крок 12), на сервері (крок 11).
- **Налаштування й секрети — при запуску.** Той самий образ отримує різні `REDIS_URL`, `DATABASE_URL`, `JWT_SECRET` через `-e` і `--env-file`.
- **Дані — на томі.** Контейнер можна видалити будь-коли; база в томі `news_data` лишається.
- **Один образ — кілька ролей.** API (`CMD` за замовчуванням), міграції (`alembic upgrade head`), бот у режимі polling (`python -m news_hub.bot`, [розібраний приклад](checkpoint.md#worked-example)).

Код застосунку майже не змінився: додався `/health/ready`, опція `--env-file` у `python -m news_hub.security` і опція `--host` у двійника Telegram.

## Файли кроку { #files }

| Файл | Що в ньому | Новий? |
|---|---|---|
| [`Dockerfile`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/Dockerfile) | `python:3.12-slim`, залежності окремим шаром, користувач `app` (UID 10001), `DATABASE_URL` на `/data`, `HEALTHCHECK` без curl, `CMD` в exec-формі | новий |
| [`.dockerignore`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/.dockerignore) | що не потрапляє в контекст збірки: `.env`, `.venv`, кеші, `*.db`, тести, файли розробки | новий |
| [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements.txt) | лише залежності роботи — вони йдуть в образ | змінено: без pytest, mypy, fakeredis |
| [`requirements-dev.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/requirements-dev.txt) | `-r requirements.txt` + `fastapi[standard]` (для `fastapi dev`), fakeredis, httpx2, pytest, pytest-asyncio, pytest-cov, mypy | новий |
| [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/api.py) | `GET /health/ready`: `SELECT 1` у базі й `PING` у Redis, інакше `503` | змінено |
| [`news_hub/security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/news_hub/security.py) | `env_lines(password, quoted)`, `python -m news_hub.security --env-file` — рядки без лапок | змінено |
| [`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/docker/test_image.py) | 6 тестів образу (лише `pytest -m docker`) | новий |
| [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/integration/test_health.py) | 3 тести `/health/ready`: усе доступне, база недоступна, Redis недоступний | новий |
| [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/unit/test_security.py) | + `test_env_lines_give_a_working_hash` (з лапками і без) | змінено |
| [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/pytest.ini) | маркер `docker`; `addopts = -m "not llm and not docker"` | змінено |
| [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/conftest.py) | маркер з назви папки: + `docker` | змінено |
| [`tests/telegram_twin.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/10_docker/tests/telegram_twin.py) | опція `--host` (0.0.0.0 — щоб до двійника дістався бот у контейнері) | змінено |
| решта `news_hub/`, `migrations/`, `docker-compose.yml` | з кроку 9 | без змін |

??? note "Структура проєкту після кроку 10"

    ```text
    news_hub/
    ├── news_hub/
    │   ├── parser.py     ← стартовий parse_rbc_news + типи: HTML → list[RawNews]
    │   ├── rss.py        ← крок 6: parse_pravda_rss — RSS «Української правди» → list[RawNews] (написав Claude Code)
    │   ├── models.py     ← NewsItem (Pydantic), validate_news, is_allowed_host
    │   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[RawNews]
    │   ├── scraper.py    ← крок 2: сторінки rbc.ua через aiohttp — разом (gather) або по черзі
    │   ├── db.py         ← крок 3: engine, сесії, get_db (сесія й транзакція на запит)
    │   ├── tables.py     ← крок 3: NewsRow; крок 9: підписки, налаштування чатів, теми, аналітика
    │   ├── repository.py ← крок 3: NewsRepository — увесь SQL; крок 9: insert_new, SubscriptionRepository …
    │   ├── cache.py      ← крок 4: клієнт Redis, NewsCache (cache-aside з версією)
    │   ├── middleware.py ← крок 4: X-Request-ID / X-Process-Time, rate limit → 429; крок 9: X-Bot-User
    │   ├── jobs.py       ← крок 4: фоновий збір, статус задачі в Redis; крок 7: пакетний аналіз LLM
    │   ├── llm.py        ← крок 7: LLMClient — GeminiClient, AnthropicClient, FakeLLM; CircuitBreaker у Redis
    │   ├── analysis.py   ← крок 7: NewsAnalysis (Pydantic), промпт, analyze_news, кеш за хешем тексту
    │   ├── security.py   ← крок 8: bcrypt, JWT, require_admin; крок 9: ролі bot/user, TokenSigner; крок 10: --env-file
    │   ├── safe_fetch.py ← крок 8: завантаження чужого URL без SSRF
    │   ├── webhooks.py   ← крок 8: підпис HMAC (час + тіло), вікно 5 хв, захист від повтору
    │   ├── bot/          ← крок 9: бот — клієнт API: factory.py, client.py, handlers.py, parsing.py,
    │   │                   views.py, keyboards.py, middlewares.py, formatting.py, settings.py; __main__ — polling
    │   ├── notify.py     ← крок 9: нові новини → підписникам (403, 429), ранковий дайджест
    │   ├── collector.py  ← крок 9: збирач за розкладом (SCRAPE_INTERVAL_MINUTES), run_schedule
    │   ├── events.py, topics.py, search.py, websearch.py, assist.py, analytics.py, live.py, … ← крок 9
    │   ├── webapp/       ← крок 9: Mini App
    │   └── api.py        ← FastAPI; крок 9: POST /api/telegram/webhook, /api/subscriptions …;
    │                       крок 10: GET /health/ready
    ├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
    ├── migrations/       ← Alembic: 0001 news … 0004 subscriptions … 0010 analytics_days
    ├── alembic.ini
    ├── Dockerfile        ← крок 10: залежності окремим шаром, користувач app, SQLite на томі /data,
    │                       HEALTHCHECK без curl, CMD у exec-формі
    ├── .dockerignore     ← крок 10: що не потрапляє в образ — .env, .venv, tests, *.db, кеші
    ├── requirements.txt  ← крок 10: лише залежності роботи (вони йдуть в образ)
    ├── requirements-dev.txt ← крок 10: + pytest, mypy, fakeredis — для розробки й тестів
    ├── docker-compose.yml ← PostgreSQL 16 (крок 3) і Redis 7 (крок 4) для розробки
    ├── pytest.ini        ← крок 5: маркери unit / integration; крок 10: docker (лише pytest -m docker)
    └── tests/
        ├── unit/, integration/   ← кроки 5–9; крок 10: integration/test_health.py
        ├── docker/       ← крок 10: test_image.py — збірка образу, що в ньому немає, користувач, healthcheck, docker stop
        ├── telegram_twin.py ← крок 9: двійник Telegram Bot API; крок 10: --host
        └── live/         ← крок 7: справжні виклики моделі — лише pytest -m llm
    ```

## Порядок читання { #reading-order }

1. [.dockerignore для Python: приклад і менший образ](image_contents.md) — старий Dockerfile над News Hub, `.dockerignore`, два файли залежностей.
2. [Docker кеш: чому pip install щоразу заново](layers_cache.md) — чому перезбирання триває секунду, а не пів хвилини.
3. [Docker non-root user: права на volume і змінні .env](user_data_env.md) — не root, том, `localhost` у контейнері, `--env-file`.
4. [Docker healthcheck без curl і коректна зупинка](health_shutdown.md) — liveness і readiness, `HEALTHCHECK`, `SIGTERM`, один процес.
5. [Контрольна точка](checkpoint.md) — тести образу, бот у контейнері, практика, самоперевірка.

Теорія до кроку — [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

## Запуск { #run }

З папки кроку `steps/10_docker`:

```bash
pip install -r requirements-dev.txt   # застосунок + pytest, mypy, fakeredis
pytest -q                             # 606 passed, 8 deselected (6 docker + 2 llm)
mypy --strict news_hub                # Success: no issues found in 43 source files
pytest -m docker                      # 6 passed — потрібен Docker, хвилина-дві
```

Образ і контейнери:

```bash
docker build -t news_hub:10 .
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run --rm -v news_data:/data news_hub:10 alembic upgrade head        # схема бази на томі
python -m news_hub.security --env-file      # спитає пароль → два рядки без лапок, поклади їх у .env
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:10
curl localhost:8000/health/ready        # {"status":"ok","checks":{"database":"ok","redis":"ok"}}
docker stop api                         # SIGTERM → uvicorn завершується сам, за 1–2 с
```

- Без `DATABASE_URL` база — SQLite на томі `/data`; PostgreSQL — `-e DATABASE_URL=postgresql+asyncpg://…`.
- Порт 8000 зайнятий — `-p 8010:8000`: ліворуч порт твого комп'ютера, праворуч — контейнера.
- Збирач за розкладом — `-e SCRAPE_INTERVAL_MINUTES=15` ([крок 9](../09_telegram_bot/scheduled_collector.md)).
- Кілька процесів uvicorn — `-e WEB_CONCURRENCY=2`; зазвичай краще більше контейнерів (крок 11).
- Прибрати за собою: `docker rm -f api redis`, `docker network rm news`, `docker volume rm news_data` (разом з базою).

Усе, що було до кроку 10, працює й без Docker: `fastapi dev`, бот `python -m news_hub.bot`, двійник Telegram `python -m tests.telegram_twin` — як у [кроці 9](../09_telegram_bot/index.md).

## Порівняння з кроком 9 { #diff }

```bash
git diff --no-index --stat steps/09_telegram_bot steps/10_docker
git diff --no-index steps/09_telegram_bot/news_hub steps/10_docker/news_hub
git diff --no-index steps/09_telegram_bot/requirements.txt steps/10_docker/requirements.txt
```

Без кешів (`__pycache__`, `.mypy_cache`): 17 файлів, `+416 −37`. Нові файли — `Dockerfile`, `.dockerignore`, `requirements-dev.txt`, `tests/docker/test_image.py` (113 рядків), `tests/integration/test_health.py` (52 рядки). У коді застосунку змінились лише `api.py` (`/health/ready`) і `security.py` (`--env-file`). Тестів стало 606 замість 600: серед нових 3 для `/health/ready` і 2 для `env_lines`; ще 6 тестів образу запускаються окремо.

## Що далі { #next }

Почни з розділу [.dockerignore для Python: приклад і менший образ](image_contents.md) і йди за [порядком читання](#reading-order); крок закриває [контрольна точка](checkpoint.md). А після кроку — ось що далі.

[Крок 11. Docker Compose і деплой](../11_compose_deploy/index.md): чотири команди `docker run` у правильному порядку, мережа й том — це вже система. Крок 11 опише її одним `docker-compose.yml`: PostgreSQL замість SQLite, міграції перед API, nginx попереду, бот поруч — і перенесе на сервер.

**Офіційна документація:** [FastAPI in Containers](https://fastapi.tiangolo.com/uk/deployment/docker/) — образ і команда запуску; [Docker: Building best practices](https://docs.docker.com/build/building/best-practices/) — шари й розмір образу.
