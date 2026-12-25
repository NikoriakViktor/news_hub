# news_hub — новинний агрегатор

Сторінки rbc.ua → `parse_rbc_news` → `RawNews` → перевірка `NewsItem` (Pydantic) → PostgreSQL / SQLite
(SQLAlchemy 2 async) → кеш Redis → FastAPI → аналіз LLM (Gemini / Anthropic) → Telegram-бот (aiogram) → образ Docker → Compose (nginx, міграції, бекап) → CI/CD (GitHub Actions).
Запис — лише адміну з JWT. Python 3.11+.

## Команди
- `pytest -m unit` — швидкі тести без бази, Redis і мережі; запускати після кожної зміни
- `pytest` — усі тести (SQLite у пам'яті + fakeredis + локальний aiohttp-сервер + FakeLLM)
- `pytest -m llm` — справжні виклики моделі; лише коли про це попросили (витрачає квоту)
- `mypy --strict news_hub` — типи; має бути чисто
- `pytest -m docker` — збірка й запуск образу (потрібен Docker); після зміни `Dockerfile`, `.dockerignore`, `requirements.txt`/`.lock`
- `docker compose up -d --build --wait` — уся система (потрібен `.env` з `.env.example`); `docker compose config` — перевірити файл
- `ADMIN_PASSWORD=… ./scripts/smoke.sh` — стек через nginx, як у CI (потрібен `.env`: `python scripts/make_env.py`)
- CI: `.github/workflows/news_hub.yml` у корені репозиторію; нова перевірка — туди ж і в `scripts/smoke.sh`
- `alembic revision --autogenerate -m "…"` після зміни `tables.py`; міграцію перечитати очима

## Структура
- `news_hub/parser.py` — HTML rbc.ua → `list[RawNews]` (лише рядки, без перевірок)
- `news_hub/models.py` — `NewsItem`, `validate_news`, перевірка доменів
- `news_hub/scraper.py` — aiohttp; `repository.py` — увесь SQL; `api.py` — ендпоінти
- `news_hub/llm.py` — `LLMClient` і провайдери, `CircuitBreaker`; `analysis.py` — `NewsAnalysis`, промпт, `analyze_news`
- `news_hub/telemetry.py` — відрізки OpenTelemetry; звернення назовні — через `outside(...)`; у відрізку немає даних людей, новий параметр адреси прихований, поки його немає в `SAFE_QUERY`
- `news_hub/streams.py` — потоки (JSON Lines, SSE); помилки, відомі заздалегідь, — у залежності, до потоку; потік закінчується `end` / `done` / `error`
- `news_hub/security.py` — пароль адміна, JWT, `AdminDep`; `safe_fetch.py` — чужі URL без SSRF; `webhooks.py` — підпис HMAC
- `news_hub/bot/` — Telegram-бот (aiogram): `factory.py`, `handlers.py`, `middlewares.py`, `formatting.py`; `notify.py` — розсилка
- `tests/telegram_twin.py` — двійник Telegram Bot API; тести бота ходять лише в нього
- `tests/unit/`, `tests/integration/`, `tests/fixtures/` — збережені сторінки для тестів; `tests/docker/` — тести образу
- `docker-compose.yml` (+ `.dev.yml`), `nginx/nginx.conf`, `scripts/backup.sh`/`restore.sh` — стек і бекап
- `Dockerfile`, `.dockerignore` — образ; `requirements.txt` — діапазони залежностей роботи, `requirements.lock` — точні
  версії з sha256 для образу; решта — `requirements-dev.txt`

## Правила
- Будь-яке джерело новин повертає `list[RawNews]`; перевіряє лише `NewsItem`. Відхилене — у `rejected`, не мовчки.
- Домени — лише точний збіг або піддомен (`host == d or host.endswith("." + d)`), ніколи `endswith(d)`.
- Тести не ходять у мережу: нова розмітка → файл у `tests/fixtures/` + тест конвеєра «парсер → модель».
- Не змінюй наявні тести, щоб вони пройшли. Якщо тест здається хибним — зупинись і поясни чому.
- Нових залежностей не додавай; якщо без неї ніяк — зупинись і поясни, навіщо вона.
- Секрети — лише зі змінних середовища; `.env` не читати й не комітити.
- Відповідь LLM — лише через `NewsAnalysis` (Pydantic); текст новини в промпті — між `<news>` і `</news>`, як дані.
- Тести не викликають справжню модель: `FakeLLM` (підміна `get_llm_client`); справжні виклики — лише `tests/live/`.
- Змінив промпт чи `NewsAnalysis` — збільш `PROMPT_VERSION` (інакше кеш віддаватиме старі відповіді).
- Новий ендпоінт запису — з `dependencies=[AdminDep]`. Публічні ендпоінти перелічено в `PUBLIC`
  (`tests/integration/test_admin_api.py`); додати туди — лише з поясненням, чому без токена можна.
- URL, який задає не код, а людина чи інша система (RSS-джерело, картинка за посиланням), сервер завантажує лише
  через `safe_fetch`, не напряму `aiohttp`/`httpx`; тести на локальному сервері — з явною `FetchPolicy`, не через
  змінні середовища. (`scraper.py` ходить лише на сторінки rbc.ua — `is_rbc_host`; перенаправлення поки не перевіряє.)
- Секрети порівнюються `hmac.compare_digest`, не `==`; секрет не кладемо в URL (шлях потрапляє в журнали).
- bcrypt (і будь-яка інша робота процесора на десяті частки секунди) в `async def` — лише через `run_in_threadpool`;
  тести цього не ловлять (з прямим викликом усі зелені), це пункт рецензії.
- Вхід адміна — два ліміти: на адресу (`LIMITS["login"]`, middleware) і на ім'я (`LoginGuard`, security.py). Відповідь
  з токеном — `Cache-Control: no-store`.
- Webhook: повтор розпізнається за `X-Webhook-Delivery` (`claim_delivery`), а не за підписом; повтор → `200` з тим самим
  завданням. Id доставки — частина підпису.
- Новий middleware, якому не потрібне тіло, — чистий ASGI (`app.add_middleware`, як `SecurityHeadersMiddleware`), а не ще
  один `@app.middleware("http")`: кожен шар BaseHTTPMiddleware змінює, коли закінчуються фонові задачі.
- Ліміти — лише з таблиці `LIMITS` (middleware.py), не новими числами в коді.
- Хто адмін у боті — `AdminSettings.telegram_ids` (`BOT_ADMIN_IDS`, security.py); власного списку адмінів у бота немає,
  без адмін-доступу API (`JWT_SECRET`, `ADMIN_PASSWORD_HASH`) адмінів у боті теж немає. `/scrape` у боті — під тим
  самим `LIMITS["scrape"]`, що й `POST /api/scrape*`.
- Бот відповідає в HTML: усе, що прийшло ззовні (ім'я, заголовок, слово), — через `esc` / `link` (bot/formatting.py);
  довгий текст — `split_message` (по рядках, ≤ 4096), ніколи зрізом рядка.
- Новий handler бота — у `build_router()`; «будь-який текст» — останнім. Роутер не робити змінною модуля.
- Тести бота — через двійник Telegram (`tests/telegram_twin.py`), не справжній api.telegram.org.
- Образ: нова залежність для роботи — у `requirements.txt`, для тестів — у `requirements-dev.txt`. Новий файл із секретами
  чи локальними даними — одразу в `.dockerignore`. CMD лише в exec-формі (JSON-масив), користувач — `app`, не root.
- Compose: адреси сервісів — за іменами (`postgres`, `redis`), не localhost; нова змінна — у `.env.example`; значення з `$` — в
  одинарних лапках. На сервері `DOCS_ENABLED=false` (Compose так і задає): `/docs` і `/openapi.json` не публікуються. Порти бази й Redis назовні не відкривати. Зовнішні сервіси (Telegram, LLM) не мають зупиняти старт API.
- Нижня межа в `requirements.txt` — справжня: CI ставить саме її (`uv --resolution lowest-direct`). Підняв API залежності — підніми межу.
- Крок 15: ті самі залежності — у `pyproject.toml` і `uv.lock`; версії звіряє `tests/unit/test_cloud.py`.
- Змінив `requirements.txt` — перегенеруй `requirements.lock` (команда — у його шапці; `--universal --python-version 3.11`).
  Образ ставить лише lock з `--require-hashes`; job `supply-chain` у CI падає, якщо lock не відповідає `requirements.txt`.
- Навчальний «секрет» у тестах чи книзі — лише точним рядком в allowlist `.gitleaks.toml` у корені, не папкою.
- Анотації типів скрізь; `logging.getLogger("news_hub")` замість `print`; коментарі й docstring — українською.
