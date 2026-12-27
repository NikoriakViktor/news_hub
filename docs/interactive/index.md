---
title: "Як працює FastAPI: інтерактивні схеми по кроках"
description: "Інтерактивні схеми FastAPI: шлях запиту, сесія бази, кеш Redis, ліміт запитів, JWT, webhook, телеграм бот, Docker Compose і CI з кодом на кожному кроці."
---

# Як працює FastAPI: інтерактивні схеми по кроках

**Коротко.** На цих схемах видно, куди йдуть дані всередині застосунку на FastAPI. Обери сценарій, натискай ‹ › і дивись, що відбувається на кожному кроці, а натиснувши блок, побачиш справжній код. Почни зі схеми «Шлях одного запиту у FastAPI»: вона показує весь шлях від адреси до відповіді.

Клікабельні схеми потоку даних: обираєш сценарій угорі, крокуєш кнопками ‹ › і бачиш, куди йдуть дані на кожному кроці.
У схемах потоку натисни блок, щоб прочитати, що там відбувається, і побачити справжній код із кроку книги (файл і функція підписані під кодом).
У практикумі SQLAlchemy замість блоків обери дію й порівняй стан об’єкта із журналом SQL. Кожна схема відкривається в новій вкладці.

## Запит, дані, кеш (кроки 2–4)

| Схема | Що показує | Розділ книги |
|---|---|---|
| [SQLAlchemy — чи збереглася новина?](session_lab.html){ target=_blank } | Три записи виконання на SQLite. Порівняй стан об’єкта, SQL і читання з іншої сесії після commit, rollback та повторного URL | [Практикум](../05_databases/session_lab.md) |
| [Шлях одного запиту у FastAPI](fastapi_request_flow.html){ target=_blank } | `GET /api/news` з query-фільтрами (`category`, `lang`, `limit`) і `POST /api/news` з JSON-тілом: Pydantic на вході (query → типи, body → `NewsCreate` → `NewsItem`), кеш Redis, SQL, Pydantic на виході (`NewsOut`); 200 MISS / HIT, 422 query, 201, 422 body, 409 | [Ядро FastAPI](../03_fastapi_core/README.md) |
| [Від HTML до NewsItem](parser_validation_flow.html){ target=_blank } | парсер → RawNews → validate_news → NewsItem або rejected; 422 на тіло запиту | [Де перевіряти дані в застосунку: Pydantic на вході](../02_typing_and_pydantic/trust_boundary.md) |
| [Сесія бази на запит](db_session_flow.html){ target=_blank } | get_db → репозиторій → flush → COMMIT / ROLLBACK → пул; міграція Alembic | [Транзакції SQLAlchemy: commit, rollback і Unit of Work](../05_databases/transactions_and_uow.md) |
| [Кеш стрічки в Redis](cache_flow.html){ target=_blank } | cache-aside: HIT, MISS → SET EX 60, інвалідація версією, Redis недоступний | [Стратегії кешування: cache-aside, інвалідація, Redis](../06_middleware_cache_jobs/caching.md) |
| [Rate limit у middleware](rate_limit_flow.html){ target=_blank } | INCR + EXPIRE NX у транзакції, фіксоване вікно, 429 + Retry-After | [Rate limit](../06_middleware_cache_jobs/rate_limiting.md) |
| [Фоновий збір: 202 і статус задачі](background_jobs_flow.html){ target=_blank } | BackgroundTasks, статус у Redis queued → running → done / failed, своя сесія | [Фонові задачі](../06_middleware_cache_jobs/background_jobs.md) |

## Інтеграції, безпека, production (кроки 7–12)

| Схема | Що показує | Розділ книги |
|---|---|---|
| [Аналіз новини LLM: провайдер, перевірка, circuit breaker](llm_analysis_flow.html){ target=_blank } | POST /api/news/{id}/analyze: make_llm, GuardedLLM, кеш, промпт, пул Gemini, NewsAnalysis з повтором, 502/503 | [Крок 7 · Circuit breaker](../tutorials/07_llm_api/circuit_breaker.md) |
| [Вхід адміна: bcrypt → JWT → захищений ендпоінт](jwt_admin_flow.html){ target=_blank } | POST /api/admin/token, ліміти входу, create_access_token, require_admin; 401/429/WWW-Authenticate | [Крок 8 · Вхід адміна](../tutorials/08_security/admin_jwt.md) |
| [SSRF і підписані webhook](ssrf_and_webhook_flow.html){ target=_blank } | check_url, PolicyResolver, перенаправлення; verify_signature, claim_delivery; 400/401/202 | [Крок 8 · SSRF](../tutorials/08_security/ssrf.md) |
| [Telegram-бот: підписка і сповіщення](telegram_bot_flow.html){ target=_blank } | /subscribe → webhook → aiogram → API → subscriptions; збирач → insert_new → розсилка; 401/403 | [Крок 9 · Підписки і розсилка](../tutorials/09_telegram_bot/subscriptions_notify.md) |
| [Запит у production: nginx → api → PostgreSQL / Redis](compose_request_flow.html){ target=_blank } | сервіси Compose, порти, X-Cache HIT/MISS, /health/ready, порядок depends_on | [Крок 11 · Docker Compose і деплой](../tutorials/11_compose_deploy/index.md) |
| [CI/CD: від PR до образу в ghcr.io](ci_cd_flow.html){ target=_blank } | події, паралельні job-и, needs/if, publish у ghcr.io, ручний деплой | [Крок 12 · CI/CD](../tutorials/12_ci_cd/index.md) |

**Офіційна документація:** [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/), [Middleware](https://fastapi.tiangolo.com/tutorial/middleware/), [Security](https://fastapi.tiangolo.com/uk/tutorial/security/) — ті самі частини потоку в офіційному підручнику; [Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html) — для практикуму SQLAlchemy.
