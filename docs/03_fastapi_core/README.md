# Частина III. Ядро FastAPI

Як FastAPI перетворює звичайну функцію з анотаціями типів на HTTP-ендпоінт: звідки береться кожен параметр, хто і коли його перевіряє, як ендпоінт отримує ресурси й звідки береться документація.

## Ментальна модель { #mental-model }

FastAPI читає **підпис функції** і за ним будує все інше. Ти пишеш одне — типи, обмеження, моделі — а отримуєш три речі одразу: перевірку вхідних даних, перетворення відповіді на JSON і опис API.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px;

    SIG["підпис функції<br>типи, Query, моделі, Depends"]
    SIG --> V["перевірка запиту<br>422 з місцем помилки"]
    SIG --> R["відповідь<br>модель → JSON"]
    SIG --> D["опис API<br>/openapi.json, /docs"]
    SIG --> DI["залежності<br>ресурси для ендпоінта"]

    class SIG warning
    class V,R,DI step
    class D success
```

## Як читати розділи { #how-to-read }

Розділи йдуть **від простого до складного**, у тому самому порядку, що й офіційний туторіал FastAPI. Кожен наступний спирається на попередній:

1. **[Що таке FastAPI](what_is_fastapi.md)** — *що це взагалі?* Starlette + Pydantic + uvicorn, `fastapi dev`, шлях запиту від мережі до функції.
2. **[Параметри шляху і запиту](path_and_query.md)** — *як читати адресу?* `/books/{book_id}`, `?limit=5`, `Path`, `Query`, `Literal`, порядок маршрутів, модель для фільтрів.
3. **[Тіло запиту і валідація](request_body.md)** — *як прийняти документ?* Від ручного `json.loads` до Pydantic-моделі: усі помилки разом, вкладені моделі, `PATCH`.
4. **[Відповідь і помилки](responses_and_errors.md)** — *що віддати назад?* Модель відповіді як фільтр, `201` і `204`, `HTTPException`, свій обробник винятків.
5. **[OpenAPI](openapi.md)** — *як усе це стає документацією?* `/docs`, `/openapi.json`, `summary`, `tags`, `responses`.
6. **[Залежності: `Depends`](dependencies.md)** — *як ендпоінт отримує ресурси?* Спільні параметри, класи, дерево залежностей, `yield`, підміна в тестах.
7. **[Залежності: час життя і ліміти](dependencies_lifecycle.md)** — *коли саме живе залежність?* `scope`, `lifespan`, lifespan-залежності, `max_concurrency`.
8. **[Більший застосунок: `APIRouter`](routers.md)** — *як розкласти застосунок на файли?* Роутери, префікси, теги, перевірка доступу на весь роутер.

Розділи 1–6 — основа, без якої не обійтись у [туторіалі](../tutorials/README.md). 7 і 8 знадобляться, щойно застосунок піде в роботу чи виросте.

Перші розділи йдуть за схемою «**спершу — простий Python** → **проблема** → **як це вирішує FastAPI**»: та сама задача без фреймворку, потім що в ній болить, потім що саме фреймворк узяв на себе. У кожному розділі є питання «Подумай»: спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Розділи { #chapters }

| Розділ | Що там | Де в News Hub |
|---|---|---|
| [Що таке FastAPI](what_is_fastapi.md) | Starlette + Pydantic + uvicorn; шлях запиту від сокета до функції | [крок 2](../tutorials/02_fastapi_basics/index.md) |
| [Параметри шляху і запиту](path_and_query.md) | `Path`, `Query`, `Annotated`, `Literal`, списки, порядок маршрутів, модель параметрів | `GET /api/news`, `GET /api/news/search` |
| [Тіло запиту і валідація](request_body.md) | Pydantic-модель у тілі, `422` з `loc`, вкладені моделі, `PATCH` з `exclude_unset` | `POST /api/scrape`, `PATCH /api/news/{news_id}` |
| [Відповідь і помилки](responses_and_errors.md) | `response_model`, `201`/`204`, `HTTPException`, `exception_handler` | `NewsOut`, `409` для дубліката, обробник `LLMError` |
| [OpenAPI: опис API з коду](openapi.md) | звідки береться `/openapi.json`; `summary`, `description`, `tags`, `responses`; `/docs` і `/redoc` | `/docs` агрегатора |
| [Залежності: `Depends`](dependencies.md) | спільні параметри, інтеграція з OpenAPI, класи, дерево й кеш на запит, `dependencies=[...]`, `yield`, `dependency_overrides` | `StoreDep`, `RowDep`, `AdminDep`, тести |
| [Залежності: час життя і ліміти](dependencies_lifecycle.md) | `scope="function"`, `lifespan`, `Depends(scope="lifespan")`, `max_concurrency` | `SessionDep` з `COMMIT` до відповіді |
| [Більший застосунок: `APIRouter`](routers.md) | роутери, `prefix`, `tags`, залежності роутера, `include_router` | [Лаба 8](../labs/lab_08_api_routers.md) |
| [FastAPI, Flask і Django](fastapi_flask_django.md) | той самий API на трьох фреймворках; ASGI і WSGI; як обрати | `examples/frameworks_compared` |
| [FastAPI і Django REST Framework](fastapi_vs_drf.md) | той самий API нотаток на обох; що чому відповідає; як обрати | `examples/fastapi_vs_drf` |

Версії, на яких перевірено приклади: FastAPI 0.166–0.168, Pydantic 2.14, uvicorn 0.56–0.57 (розділи 2–4 і 6, 8 — FastAPI 0.168.1, 2026-12-16). Нижня межа в `requirements.txt` кроку 2 — `fastapi>=0.166` (Python 3.11+); що нового у FastAPI 0.163–0.166 — [довідник](../reference/whats_new.md).

## На практиці — Zero to Hero { #practice }

- [Крок 2. Перший API на FastAPI](../tutorials/02_fastapi_basics/index.md) — `steps/02_fastapi_basics`
- [Крок 3. База даних](../tutorials/03_sqlalchemy_alembic/index.md) — залежність `get_store` поступається сесії бази
- [Крок 8. Безпека](../tutorials/08_security/index.md) — залежність `AdminDep` перевіряє JWT
