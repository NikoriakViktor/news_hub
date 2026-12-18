# news_hub — новинний агрегатор (крок 1: FastAPI над словниками)

Наскрізний проєкт книги: парсер новин → API → перевірені моделі → база → кеш → підсумки від LLM → Telegram-бот → Docker. Кожен крок — рефакторинг проєкту попереднього.

| Крок | Що додається |
|---|---|
| **1** | **FastAPI над словниками: `GET /api/news`, `POST /api/scrape`, `/docs`, Postman** ← ти тут |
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

## Що тут

```
news_hub/
├── news_hub/
│   ├── parser.py     ← стартовий parse_rbc_news: HTML → list[dict]
│   ├── snapshot.py   ← знімок стрічки: data/rbc_news_snapshot.json → list[dict]
│   ├── scraper.py    ← сторінки rbc.ua через aiohttp — разом (gather) або по черзі
│   ├── store.py      ← NewsStore — словники в пам'яті; мова й джерело — з рядка URL (крок 3 → SQLAlchemy)
│   └── api.py        ← FastAPI — /api/news, /api/news/stats, POST /api/scrape
├── pyproject.toml    ← [tool.fastapi] entrypoint — звідки `fastapi dev` бере застосунок
├── data/rbc_news_snapshot.json   ← 168 новин, зібраних parse_rbc_news
├── postman/news_hub.postman_collection.json   ← запити з перевірками
└── tests/            ← pytest: парсер, API (TestClient); test_pain_* — що цей код пропускає
```

## Запуск

```bash
pip install -r requirements.txt
pytest                      # 15 тестів
fastapi dev
```

- http://127.0.0.1:8000/docs — Swagger UI: спершу `POST /api/scrape` з `{"source": "snapshot"}`, потім `GET /api/news`;
- Postman: Import → `postman/news_hub.postman_collection.json` → Run collection.

Тести `test_pain_*` проходять — і це погана новина: вони фіксують, що сервер віддає сміття, `/docs` не знає полів
новини, а мова вгадується за шматком рядка. Крок 2 закриває ці болі моделями Pydantic.

Розбір — [Крок 1 у книзі](https://nikoriakviktor.github.io/news_hub/tutorials/01_fastapi_basics/).
