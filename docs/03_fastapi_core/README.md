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

Кожен розділ іде за однією схемою:

1. **Спершу — простий Python.** Та сама задача без фреймворку, на стандартній бібліотеці, зі справжнім виводом. Тут видно всю ручну роботу.
2. **Проблема.** Що в цьому коді болить: повтори, помилки по одній, документація окремо від коду, неможливо підмінити в тестах.
3. **Як це вирішує FastAPI.** Та сама задача з FastAPI і що саме фреймворк взяв на себе.

FastAPI робить багато невидимої роботи. Простий Python показує, **яку** саме.

## Розділи { #chapters }

| Розділ | Що там | Де в News Hub |
|---|---|---|
| [Що таке FastAPI](what_is_fastapi.md) | Starlette + Pydantic + uvicorn; шлях запиту від сокета до функції | [крок 2](../tutorials/02_fastapi_basics/index.md) |
| [Маршрути, параметри і валідація](routes_and_validation.md) | шлях, рядок запиту, тіло; `Query`, `Literal`; `422`; `response_model`; `HTTPException`; порядок маршрутів | `GET /api/news`, `POST /api/scrape` |
| [Залежності: `Depends` і `lifespan`](dependencies.md) | DI, ланцюжки залежностей, кеш на запит, `yield`-залежності, `dependency_overrides`, `lifespan` | `StoreDep`, `get_scrapers`, тести |
| [OpenAPI: опис API з коду](openapi.md) | звідки береться `/openapi.json`; `summary`, `description`, `tags`, `responses`; `/docs` і `/redoc` | `/docs` агрегатора |
| [FastAPI, Flask і Django](fastapi_flask_django.md) | той самий API на трьох фреймворках; ASGI і WSGI; як обрати | `examples/frameworks_compared` |
| [FastAPI і Django REST Framework](fastapi_vs_drf.md) | той самий API нотаток на обох; що чому відповідає; як обрати | `examples/fastapi_vs_drf` |

Версії, на яких перевірено приклади (2026-12-09): FastAPI 0.166, Starlette 1.10, Pydantic 2.14, uvicorn 0.56. Нижня межа в `requirements.txt` кроку 2 — `fastapi>=0.166` (Python 3.11+); що нового у FastAPI 0.163–0.166 — [довідник](../reference/whats_new.md).

## На практиці — Zero to Hero { #practice }

- [Крок 2. Перший API на FastAPI](../tutorials/02_fastapi_basics/index.md) — `steps/02_fastapi_basics`
- [Крок 3. База даних](../tutorials/03_sqlalchemy_alembic/index.md) — залежність `get_store` поступається сесії бази
- [Крок 8. Безпека](../tutorials/08_security/index.md) — залежність `AdminDep` перевіряє JWT
