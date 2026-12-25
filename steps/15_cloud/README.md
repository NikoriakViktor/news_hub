# news_hub — новинний агрегатор (крок 15: хмара)

Наскрізний проєкт книги: парсер новин → API → перевірені моделі → база → кеш → підсумки від Gemini → Telegram-бот → Docker. Кожен крок — рефакторинг проєкту попереднього.

| Крок | Що додається |
|---|---|
| 1 | FastAPI над словниками: `GET /api/news`, `POST /api/scrape`, `/docs`, Postman |
| 2 | типи і Pydantic: `NewsItem`, `validate_news`, відповіді API — моделі |
| 3 | SQLAlchemy: новини в базі, унікальний `url`, повний CRUD, Alembic |
| 4 | middleware, кеш і rate limit на Redis, фоновий збір |
| 5 | тести: unit / integration, HTML-фікстури, мок і фейк мережі, httpx, покриття |
| 6 | Claude Code у проєкті: CLAUDE.md, дозволи, hook; друге джерело — RSS «Української правди», написане AI за тестами |
| 7 | LLM: підсумок, тема, тональність, ключові слова — Gemini (або Anthropic) за спільним інтерфейсом, перевірка Pydantic, кеш, circuit breaker |
| 8 | безпека: запис лише адміну з JWT, RSS-джерела за URL без SSRF, підписані webhook |
| 9 | Telegram-бот: `/news`, `/digest`, підписки на слова й сповіщення, webhook у FastAPI |
| 10 | Docker: образ застосунку — `Dockerfile`, `.dockerignore`, користувач без root, HEALTHCHECK, `/health/ready` |
| 11 | Compose: nginx → api → PostgreSQL + Redis, міграції окремим кроком, бот; реальний IP клієнта за nginx; бекап |
| 12 | CI/CD: GitHub Actions на кожен PR — тести ×2 Python, мінімальні версії, PostgreSQL, mypy, образ + smoke; образ у ghcr.io з main |
| 13 | потоки: експорт стрічки (JSON Lines), перебіг задачі й підсумок дня слово за словом (Server-Sent Events) |
| 14 | телеметрія: OpenTelemetry — де саме минув час запиту; Jaeger; пауза після збою Redis; трасування без чужих даних |
| **15** | **хмара: що поїде в FastAPI Cloud, розклад за запитом зовні, адреса бази від хостингу** ← ти тут |

## Що тут

```
news_hub/
├── news_hub/
│   ├── parser.py     ← стартовий parse_rbc_news + типи: HTML → list[RawNews]
│   ├── rss.py        ← крок 6: parse_pravda_rss — RSS «Української правди» → list[RawNews] (написав Claude Code)
│   ├── models.py     ← NewsItem (Pydantic), validate_news, is_allowed_host (rbc.ua, pravda.com.ua, epravda.com.ua)
│   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[RawNews]
│   ├── scraper.py    ← крок 2: сторінки rbc.ua через aiohttp — разом (gather) або по черзі
│   ├── db.py         ← крок 3: engine, сесії, get_db (сесія й транзакція на запит)
│   ├── tables.py     ← крок 3: NewsRow — таблиця news (SQLAlchemy 2.0)
│   ├── repository.py ← крок 3: NewsRepository — увесь SQL; замінив NewsStore з кроку 2
│   ├── cache.py      ← крок 4: клієнт Redis, NewsCache (cache-aside з версією)
│   ├── middleware.py ← крок 4: X-Request-ID / X-Process-Time, rate limit → 429, інвалідація кешу
│   ├── jobs.py       ← крок 4: фоновий збір, статус задачі в Redis; крок 7: пакетний аналіз LLM
│   ├── llm.py        ← крок 7: LLMClient — GeminiClient (пул моделей), AnthropicClient, FakeLLM; CircuitBreaker у Redis
│   ├── analysis.py   ← крок 7: NewsAnalysis (Pydantic), промпт, analyze_news (перевірка + 1 повтор), кеш за хешем тексту
│   ├── security.py   ← крок 8: пароль адміна (bcrypt), JWT, require_admin (401 / 403 / 503)
│   ├── safe_fetch.py ← крок 8: завантаження чужого URL без SSRF — схема, порт, IP після DNS, кожне перенаправлення
│   ├── webhooks.py   ← крок 8: підпис HMAC (час + тіло), вікно 5 хв, захист від повтору
│   ├── bot/          ← крок 9: aiogram — factory.py (Bot, Dispatcher), handlers.py (команди), middlewares.py
│   │                   (rate limit, сесія бази на update), formatting.py (HTML, 4096), settings.py; __main__ — polling
│   ├── telemetry.py  ← крок 14: відрізки бази, Redis і моделі; що з адреси запиту не записуємо
│   ├── streams.py    ← крок 13: перебіг задачі й підсумок дня подіями SSE, останній рядок експорту
│   ├── notify.py     ← крок 9: нові новини → підписникам (403 — видалити підписки, 429 — retry_after)
│   └── api.py        ← FastAPI: /api/news (+ CRUD, кеш), /stats, POST /api/scrape, /api/scrape/jobs,
│                       POST /api/news/{id}/analyze, /api/analyze/jobs; крок 8: /api/admin/token, /api/sources,
│                       POST /api/webhooks/scrape; запис — лише з токеном адміна; крок 9: POST /api/telegram/webhook
├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
├── migrations/       ← крок 3: Alembic — версії схеми бази (0001: таблиця news; 0002: колонки аналізу LLM; 0003: таблиця sources; 0004: таблиця subscriptions)
├── alembic.ini
├── Dockerfile        ← крок 10: образ застосунку: залежності окремим шаром, користувач app,
│                       SQLite на томі /data, HEALTHCHECK без curl, CMD у exec-формі
├── .dockerignore     ← крок 10: що не потрапляє в образ — .env, .venv, tests, *.db, кеші
├── requirements.txt  ← крок 10: лише залежності роботи, діапазони «>=» (що підтримуємо)
├── requirements.lock ← крок 12: точні версії з sha256 (69 записів, 68 пакетів) — саме їх ставить образ (--require-hashes)
├── pyproject.toml, uv.lock ← крок 15: ті самі залежності й версії для FastAPI Cloud
├── .fastapicloudignore ← крок 15: що лишається вдома — бази, резервні копії, тести
├── scripts/tick.py   ← крок 15: штовхнути розклад підписаним запитом
├── requirements-dev.txt ← крок 10: + pytest, mypy, fakeredis — для розробки й тестів
├── docker-compose.yml ← крок 11: уся система — postgres, redis, migrate, api, nginx; профілі polling (бот) і twin
├── docker-compose.dev.yml ← крок 11: розробка — порти бази й Redis лише на 127.0.0.1
├── nginx/nginx.conf  ← крок 11: проксі до api, X-Forwarded-For перезаписується (реальний IP для rate limit),
│                       server_tokens off (без версії nginx)
├── scripts/          ← крок 11: backup.sh / restore.sh — pg_dump з контейнера, set -euo pipefail;
│                       крок 12: make_env.py (.env з випадковими секретами), smoke.sh (стек через nginx, як у CI)
├── .env.example      ← крок 11: усі змінні стеку; значення з `$` — в одинарних лапках
├── postman/news_hub.postman_collection.json   ← 18 запитів з перевірками; пароль адміна — змінна adminPassword
├── examples/         ← before_dict.py / after_typed.py — що бачить mypy; крок 13: streams_server.py і streams_client.py
│                       (потоки без ключа), streams_traps.py (пастки), export_memory.py (замір пам'яті)
├── CLAUDE.md         ← крок 6: інструкції для AI-асистента — команди, структура, правила проєкту
├── .claude/          ← крок 6: settings.json (дозволи), hooks/unit_tests.py (pytest -m unit після правок),
│                       skills/add-news-source/ (/add-news-source)
├── pytest.ini        ← крок 5: маркери unit / integration, asyncio; крок 10: docker (лише pytest -m docker)
├── .coveragerc       ← крок 5: покриття гілок, concurrency = thread,greenlet (async SQLAlchemy)
└── tests/
    ├── conftest.py   ← фікстура html("…"), маркер за папкою
    ├── factories.py  ← make_raw(**зміни) — тестова новина
    ├── fixtures/     ← збережені сторінки: справжній фрагмент rbc.ua, демо-розмітка, pravda_rss.xml (навчальний знімок RSS)
    ├── unit/         ← парсер, модель, конвеєр, скрапер під моком; test_pravda.py — специфікація для AI,
    │                   test_pravda_review.py — що знайшла рецензія його коду
    ├── integration/  ← API (TestClient і httpx.AsyncClient), CRUD, Redis, справжній get_db,
    │                   скрапер проти локального aiohttp-сервера; test_analyze_api.py — аналіз LLM через API;
    │                   крок 8: test_admin_api.py (хто може писати), test_sources_ssrf.py, test_webhooks_api.py;
    │                   крок 9: test_bot.py (команди), test_notify.py, test_telegram_webhook.py
    ├── docker/       ← крок 10: test_image.py — збірка образу, що в ньому немає, користувач, healthcheck, docker stop
    ├── telegram_twin.py ← крок 9: двійник Telegram Bot API (aiohttp): записує виклики, правила HTML, 403 / 429
    └── live/         ← крок 7: справжні виклики моделі — лише pytest -m llm (потрібен ключ і мережа)
```

## Запуск

```bash
pip install -r requirements-dev.txt   # застосунок + pytest, mypy, fakeredis
pytest                      # 609 тестів: SQLite у пам'яті + fakeredis + локальні aiohttp-сервери + двійник Telegram + FakeLLM
pytest -m unit              # лише швидкі, без бази, Redis і мережі
pytest --cov=news_hub       # покриття (налаштування — .coveragerc)
mypy --strict news_hub      # перевірка типів
pytest -m docker            # крок 10: 6 тестів образу (потрібен Docker)

# база: без DATABASE_URL — файл news_hub.db (SQLite); з PostgreSQL і Redis з Compose (cp .env.example .env спершу):
docker compose -f docker-compose.yml -f docker-compose.dev.yml up -d postgres redis
export DATABASE_URL=postgresql+asyncpg://news:<POSTGRES_PASSWORD>@localhost:5432/news_hub   # Windows: set DATABASE_URL=...
export REDIS_URL=redis://localhost:6379/0                                                   # без Redis: REDIS_URL=fakeredis://

alembic upgrade head        # створити / оновити таблиці
fastapi dev
```

### Хмара (крок 15)

Розгортання — `fastapi deploy` (потрібен обліковий запис FastAPI Cloud; у книзі його не запускали). Що поїде, вирішує
`.fastapicloudignore`; залежності — `pyproject.toml` і `uv.lock` (після зміни `requirements.txt` онови й їх: `uv lock`).
`DATABASE_URL` можна брати від хостингу як є: `postgresql://…?sslmode=require` застосунок перетворює сам.

Без запитів застосунок там засинає, і розклад усередині процесу — теж. Тоді його штовхають зовні, кілька разів на годину:

```bash
NEWS_HUB_URL=https://… WEBHOOK_SECRET=… python scripts/tick.py     # POST /api/webhooks/tick
```

### Телеметрія (крок 14)

```bash
python examples/print_trace.py       # приймач без Docker: друкує кожен запит деревом (порт 4318)
FASTAPI_OTEL_AUTO_CONFIGURE=true OTEL_SERVICE_NAME=news-hub OTEL_METRICS_EXPORTER=none \
  OTEL_EXPORTER_OTLP_ENDPOINT=http://localhost:4318 fastapi dev news_hub/api.py
```

З Compose: `FASTAPI_OTEL_AUTO_CONFIGURE=true` у `.env`, потім `docker compose --profile tracing up -d --wait` і
`http://localhost:16686`. Без цієї змінної застосунок нікуди нічого не надсилає. Номер `trace=` у журналі — для
пошуку в Jaeger. Значень SQL, ключів Redis, промптів, `chat_id` і слів пошуку в трасуванні немає
(`tests/unit/test_telemetry.py`).

### Потоки (крок 13)

Без ключа, мережі й оплати: справжній застосунок, а модель — `FakeLLM`, що «пише» по слову.

```bash
DATABASE_URL=sqlite+aiosqlite:///demo.db alembic upgrade head
DATABASE_URL=sqlite+aiosqlite:///demo.db REDIS_URL=fakeredis:// python examples/streams_server.py   # друкує токен адміна
python examples/streams_client.py export|summary|job <токен>       # в іншому терміналі: на якій секунді що прийшло
python examples/export_memory.py                                   # 100 000 новин: список проти потоку, час і пам'ять
```

| Ендпоінт | Формат | Остання подія |
|---|---|---|
| `GET /api/news/export` | JSON Lines | рядок `{"end": true, …}` |
| `GET /api/jobs/{job_id}/events` | Server-Sent Events | `done` або `error` |
| `POST /api/analytics/summary/stream` | Server-Sent Events | `done` або `error` |

Немає останньої події — відповідь обірвалась, хоча код і `200`.

### CI/CD (крок 12)

Workflow перевіряє `steps/12_ci_cd`; щоб він перевіряв цю папку, зміни в ньому `PROJECT` і `paths`.

Workflow — у корені репозиторію: [`.github/workflows/news_hub.yml`](../../.github/workflows/news_hub.yml). На кожен PR, що змінює
цю папку: `pytest` на Python 3.11 і 3.13, мінімальні версії залежностей (`uv --resolution lowest-direct`), PostgreSQL + Redis
і `alembic check`, `mypy --strict`, тести образу й smoke-тест стеку, а job `supply-chain` — `requirements.lock` відповідає
`requirements.txt`, `pip-audit` (відомі вразливості в lock) і gitleaks по всій історії git (`.gitleaks.toml` у корені).
Push у `main` — ще й образ у `ghcr.io`, лише коли пройшли всі шість job. Локально — те саме:

```bash
pip install -r requirements-dev.txt && pytest && mypy --strict news_hub && pytest -m docker
ADMIN_PASSWORD=… python scripts/make_env.py      # .env з випадковими секретами (якщо .env ще немає)
ADMIN_PASSWORD=… ./scripts/smoke.sh               # стек через nginx: готовність, вхід, збір, /docs закрито, заголовки безпеки,
                                                  # nginx без версії, база без портів; потім down -v
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock   # після зміни requirements.txt
uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
```

### Уся система в Compose (крок 11)

```bash
cp .env.example .env                  # заповнити: POSTGRES_PASSWORD, рядки з python -m news_hub.security
docker compose up -d --build --wait   # postgres → migrate → api (healthy) → nginx
curl localhost/health/ready           # {"status":"ok","checks":{"database":"ok","redis":"ok"}}
docker compose logs -f api            # журнал
docker compose up -d --build --wait   # оновлення після git pull: перезбирається й перезапускається лише змінене
./scripts/backup.sh                   # backups/news_hub-….sql.gz
./scripts/restore.sh backups/news_hub-….sql.gz
docker compose down                   # зупинити (дані — у томі pgdata; down -v видалить і їх)
```

- api назовні не відкритий — лише через nginx. IP клієнта (rate limit входу, крок 8) — з `X-Forwarded-For`, який nginx
  перезаписує, а uvicorn приймає лише від nginx (`FORWARDED_ALLOW_IPS` = адреса nginx, типово `172.28.0.10`; підмережу й адресу міняють `EDGE_SUBNET` і
  `NGINX_IP` у `.env`, якщо `172.28.0.0/24` на машині зайнята).
- `/docs`, `/redoc` і `/openapi.json` у Compose вимкнено (`DOCS_ENABLED: ${DOCS_ENABLED:-false}`); увімкнути — `DOCS_ENABLED=true`
  у `.env`. nginx не показує своєї версії (`server_tokens off`); заголовки безпеки ставить застосунок, HSTS — лише з TLS.
- Міграції — окремий сервіс `migrate` (один раз, до api), а не при старті кожного api.
- Бот у режимі polling: `docker compose --profile polling up -d`. З `TELEGRAM_WEBHOOK_URL` — усередині api;
  реєстрація в Telegram — у фоні з повторами, недоступний Telegram не зупиняє API.
- Двійник Telegram для локальної перевірки: `docker compose --profile twin up -d`, у `.env` — `BOT_TOKEN=123456:TEST-TOKEN`,
  `TELEGRAM_API_URL=http://twin:8081`, `TELEGRAM_WEBHOOK_URL=http://nginx/api/telegram/webhook` і секрет.

### Docker (крок 10)

```bash
docker build -t news_hub:14 .
docker network create news
docker run -d --name redis --network news redis:7-alpine
docker run --rm -v news_data:/data news_hub:14 alembic upgrade head        # схема бази на томі
docker run -d --name api --network news -p 8000:8000 -v news_data:/data \
    -e REDIS_URL=redis://redis:6379/0 --env-file .env news_hub:14
curl localhost:8000/health/ready        # {"status":"ok","checks":{"database":"ok","redis":"ok"}}
docker stop api                         # SIGTERM → uvicorn завершується сам, за 1–2 с
```

- `REDIS_URL=redis://localhost:…` у контейнері — це сам контейнер, а не твій комп'ютер: інші контейнери — за
  іменем у спільній мережі (`redis`).
- `--env-file` бере значення **буквально**, разом з лапками: рядки для нього — `python -m news_hub.security --env-file`.
- Без `DATABASE_URL` база — SQLite на томі `/data`; PostgreSQL — `-e DATABASE_URL=postgresql+asyncpg://…`.
- `/health` — «процес живий» (HEALTHCHECK образу), `/health/ready` — база й Redis відповідають (інакше 503).
- Кілька процесів uvicorn — `-e WEB_CONCURRENCY=2`; зазвичай краще більше контейнерів (крок 11).

### Telegram-бот (крок 9)

Без `BOT_TOKEN` бота немає — API працює як раніше. Токен дає @BotFather у Telegram (`/newbot`); це секрет,
лише в змінних середовища.

```bash
# розробка: polling — бот сам питає Telegram про нові повідомлення
BOT_TOKEN=… python -m news_hub.bot

# сервер: webhook — Telegram надсилає update на POST /api/telegram/webhook (лише https)
export BOT_TOKEN=… TELEGRAM_WEBHOOK_URL=https://news.example/api/telegram/webhook
export TELEGRAM_WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
uvicorn news_hub.api:app          # при старті — setWebhook із секретом; при зупинці webhook лишається
```

Без мережі й токена — двійник Telegram Bot API (`tests/telegram_twin.py`):

```bash
python -m tests.telegram_twin --port 8081                  # «Telegram» на 127.0.0.1:8081
BOT_TOKEN=123456:TEST-TOKEN TELEGRAM_API_URL=http://127.0.0.1:8081 python -m news_hub.bot
curl -X POST localhost:8081/_twin/say -d '{"text": "/news", "chat_id": 1001}'   # «користувач» пише боту
curl localhost:8081/_twin/sent?chat_id=1001                                     # що відповів бот
```

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `BOT_TOKEN` | — | токен бота; без нього бот вимкнений |
| `TELEGRAM_WEBHOOK_URL` / `TELEGRAM_WEBHOOK_SECRET` | — | webhook у FastAPI; секрет — 32–256 символів `A-Z a-z 0-9 _ -` |
| `TELEGRAM_API_URL` | api.telegram.org | інший сервер Bot API (двійник, локальний Bot API server) |
| `BOT_ADMIN_IDS` | — | `user_id` через кому: кому дозволено `/scrape` у боті. Частина адмін-доступу (`AdminSettings`): без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` — помилка при старті, як і не числовий id |

Команди: `/news [N]`, `/digest`, `/subscribe <слово>`, `/unsubscribe <слово>`, `/subscriptions`, `/help`;
адміну — `/scrape [snapshot]` (під тим самим лімітом, що `POST /api/scrape*`: `RATE_LIMIT_REQUESTS` за `RATE_LIMIT_WINDOW` с). Після кожного збору (API, фонова задача, RSS-джерело) нові новини, у заголовку
яких є слово підписки, приходять у чат.

### Адмін, RSS-джерела і webhook (крок 8)

Читати новини може будь-хто; змінювати, збирати, аналізувати й додавати джерела — лише адмін з токеном.
Без `JWT_SECRET` і `ADMIN_PASSWORD_HASH` ці ендпоінти відповідають `503`, а занадто короткий секрет не дасть
застосунку стартувати. У середовищі — **хеш** пароля, не пароль:

```bash
python -m news_hub.security          # спитає пароль → рядки ADMIN_PASSWORD_HASH='$2b$12$…' і JWT_SECRET='…'
export ADMIN_PASSWORD_HASH='$2b$12$…' JWT_SECRET='…'      # одинарні лапки: у хеші є $
export WEBHOOK_SECRET="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"   # якщо потрібен webhook
fastapi dev

TOKEN=$(curl -s -X POST localhost:8000/api/admin/token -H 'Content-Type: application/json' \
        -d '{"username": "admin", "password": "…"}' | python -c 'import json,sys; print(json.load(sys.stdin)["access_token"])')
curl -X POST localhost:8000/api/scrape -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
     -d '{"source": "snapshot"}'
```

У Swagger — кнопка **Authorize** (вставити `access_token`). RSS-джерело: `POST /api/sources`
з `{"url": "https://www.pravda.com.ua/rss/view_news/", "name": "Українська правда"}`, потім
`POST /api/sources/1/fetch`. Адреси всередині мережі (localhost, 10.x, 192.168.x, 169.254.169.254, …) — `400`.

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `JWT_SECRET` | — | ключ підпису токенів, ≥ 32 символи |
| `ADMIN_USERNAME` / `ADMIN_PASSWORD_HASH` | `admin` / — | вхід адміна; хеш — `python -m news_hub.security` |
| `JWT_EXPIRE_MINUTES` | `30` | скільки живе токен |
| `LOGIN_RATE_LIMIT` / `LOGIN_RATE_WINDOW` | `5` / `300` | спроб входу з однієї адреси за вікно, с |
| `LOGIN_FAIL_LIMIT` / `LOGIN_FAIL_WINDOW` | `20` / `900` | невдалих входів під одним ім'ям з усіх адрес за вікно, с; далі — `429` до кінця вікна |
| `DOCS_ENABLED` | `true` | `false` / `0` / `no` / `off` — без `/docs`, `/redoc` і `/openapi.json` (Compose на сервері задає `false`) |
| `WEBHOOK_SECRET` | — | спільний секрет для підпису `POST /api/webhooks/scrape`; без нього — `503` |

Webhook підписує відправник: `X-Webhook-Timestamp: <unix-час>`, `X-Webhook-Delivery: <id події>` (8–64 символи
`A-Z a-z 0-9 _ -`, наприклад `uuid4().hex`) і `X-Webhook-Signature: sha256=<HMAC-SHA256(WEBHOOK_SECRET, "<час>.<id>." + тіло)>`
(функція `news_hub.webhooks.sign`). Повтор тієї самої доставки (той самий id, навіть з новим часом і підписом) — `200`
з тим самим завданням, збір не запускається вдруге.

Вхід адміна обмежено двічі: 5 спроб за 300 с з однієї адреси і 20 невдач за 900 с під одним ім'ям з усіх адрес
(`LoginGuard`; ціна — чужий перебір може на ці 15 хв закрити вхід і справжньому адміну). Відповідь з токеном —
`Cache-Control: no-store`. Кожна відповідь має заголовки безпеки (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`,
`Referrer-Policy: no-referrer`, `Cross-Origin-Opener-Policy: same-origin`; JSON — ще CSP `default-src 'none'`).

### Аналіз LLM (крок 7)

Ключ — лише змінна середовища, ніколи не в коді й не в git. Без ключа все, крім аналізу, працює;
`POST /api/news/{id}/analyze` відповідає `503 LLM не налаштовано`.

```bash
export GEMINI_API_KEY=…          # безкоштовний ключ: aistudio.google.com → Get API key
fastapi dev
# або без ключа й мережі — фейкова модель: LLM_PROVIDER=fake fastapi dev
# Anthropic замість Gemini: LLM_PROVIDER=anthropic ANTHROPIC_API_KEY=… ANTHROPIC_MODEL=<назва моделі>

pytest -m llm                    # справжні виклики (витрачають квоту); без ключа — пропускаються
```

| Змінна | За замовчуванням | Що робить |
|---|---|---|
| `LLM_PROVIDER` | `gemini` | `gemini`, `anthropic` або `fake` |
| `GEMINI_MODELS` | `gemini-2.5-flash,…` | пул моделей через кому — перша, що відповіла |
| `LLM_TIMEOUT` / `LLM_MAX_TOKENS` | `30` / `2048` | секунд на запит / стеля відповіді |
| `ANALYZE_RATE_LIMIT` | `10` | запитів до LLM за хвилину з однієї адреси |

Swagger (спершу Authorize — крок 8): `POST /api/scrape` (`{"source": "snapshot"}`) → `POST /api/news/1/analyze` → `POST /api/analyze/jobs`
(`{"limit": 20}`) → `GET /api/news/stats` (поля `ai_category`, `sentiment`) → `GET /api/news?sentiment=негативна`.

Ті самі тести на справжніх серверах: `TEST_DATABASE_URL=postgresql+asyncpg://news:news@localhost:5432/news_hub_test TEST_REDIS_URL=redis://localhost:6379/15 pytest` (базу `news_hub_test` створи заздалегідь; Redis-база 15 очищується перед кожним тестом). Лише так ловиться гонка в rate limit: fakeredis не віддає керування циклу подій, тож одночасних запитів на ньому не буває (`tests/integration/test_async_api.py`).

- http://127.0.0.1:8000/docs — Swagger UI: Authorize, потім `POST /api/scrape` з `{"source": "snapshot"}`, потім `GET /api/news`;
- Postman: Import → `postman/news_hub.postman_collection.json` → змінна `adminPassword` → Run collection;
- без Postman: `npx newman run postman/news_hub.postman_collection.json --env-var adminPassword=…`.

Свіжа стрічка (коли `www.rbc.ua` доступний з мережі) — `POST /api/scrape` з `{}` або
`{"mode": "sequential"}`; у відповіді — час кожної сторінки й помилки, якщо сторінка не завантажилась.

Крок 6: `rss.py` і зміни в `models.py` написав Claude Code (`claude -p`) за специфікацією `tests/unit/test_pravda.py`.
Рецензія його коду — `tests/unit/test_pravda_review.py`.

Розбір змін — [Крок 15 у книзі](https://nikoriak.dev/news_hub/tutorials/15_cloud/).
