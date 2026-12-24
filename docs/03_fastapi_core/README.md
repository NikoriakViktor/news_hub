# Частина II. Ядро FastAPI

Як FastAPI перетворює звичайну функцію з анотаціями типів на HTTP-ендпоінт: звідки береться кожен параметр, хто і коли його перевіряє, як ендпоінт отримує ресурси й звідки береться документація.

## Що болить без фреймворку { #pains }

Уяви, що API для книжок ти пишеш на чистому Python, як у [Частині I](../01_http_and_rest/README.md). Працює. Але вже на третьому ендпоінті з'являються три болі:

1. **Десять рядків перед першим рядком справи.** Кожен ендпоінт починається однаково: дістати `limit` з рядка запиту, перетворити на `int`, перевірити межі, на помилку повернути `400` з текстом. Те саме для `book_id`, те саме для тіла. Скопіював у п'ять місць, в одному забув перевірку, і `limit=-1` дійшов до бази.
2. **Документація бреше.** Ти додав параметр `lang`, а README і колекцію Postman оновити забув. Клієнт дізнається про `lang` з коду або ніяк.
3. **Кожна функція сама дістає свої ресурси.** З'єднання з базою, поточного користувача, налаштування кожен ендпоінт бере з глобальної змінної. У тесті їх не підміниш, а закрити з'єднання хтось та й забуде.

Ця частина закриває їх по черзі. Перший біль — розділи 2–4: типи в підписі функції замість ручного розбору. Другий — розділ 5: опис API будується з того самого підпису, тож розійтися з кодом не може. Третій — розділи 6–7: `Depends`. Коли файл виросте до 800 рядків, з'явиться четвертий біль, і його закриває розділ 8.

## Ментальна модель { #mental-model }

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

FastAPI читає **підпис функції** і за ним будує все інше. Ти пишеш одне — типи, обмеження, моделі — а отримуєш три речі одразу: перевірку вхідних даних, перетворення відповіді на JSON і опис API.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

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
| [Що таке FastAPI](what_is_fastapi.md) | Starlette + Pydantic + uvicorn; шлях запиту від сокета до функції | [крок 1](../tutorials/01_fastapi_basics/index.md) |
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

## Чого FastAPI не вирішить { #limits }

FastAPI забирає рутину на межі HTTP. Але решту роботи ти робиш сам:

- **Бази, міграцій, адмінки й входу в FastAPI немає.** Django дає їх одразу, а тут ти обираєш і з'єднуєш їх сам: [Частина V](../05_databases/README.md), [Частина VIII](../08_security/README.md).
- **Перевіряється форма запиту, а не правила між записами.** Що заголовок не довший за 200 символів, FastAPI перевірить. Що такий заголовок уже є в базі, знає лише база й твій код (`409`).
- **`async def` не робить код неблокуючим.** Виклик `requests.get` всередині `async def` зупиняє весь сервер: [Частина IV](../04_async/README.md).
- **OpenAPI описує лише те, що ти написав.** Якщо ендпоінт повертає `404`, а `responses={404: ...}` ти не вказав, у документації цього `404` не буде.
- **Перевірити дані, які прийшли не через HTTP, FastAPI не може:** рядок бази, відповідь іншого сервісу, вивід LLM. Для них потрібен Pydantic напряму: [Частина III](../02_typing_and_pydantic/README.md).

## На практиці — Zero to Hero { #practice }

- [Крок 1. Перший API на FastAPI](../tutorials/01_fastapi_basics/index.md) — `steps/01_fastapi_basics`
- [Крок 3. База даних](../tutorials/03_sqlalchemy_alembic/index.md) — залежність `get_store` поступається сесії бази
- [Крок 8. Безпека](../tutorials/08_security/index.md) — залежність `AdminDep` перевіряє JWT
- Маршрут нотаток — [розділи 1–7](../notes_tutorial/01_first_api.md): від першого ендпоінта до проєкту з файлів з `APIRouter`; висновки — у [розділі 20](../notes_tutorial/django_or_fastapi.md).

Далі: [Що таке FastAPI](what_is_fastapi.md) — як звичайна функція стає ендпоінтом; на цьому стоять усі наступні розділи.

**Офіційна документація:** [Tutorial — User Guide](https://fastapi.tiangolo.com/uk/tutorial/) — офіційний порядок тем; [Reference](https://fastapi.tiangolo.com/reference/) — усі класи й параметри.
