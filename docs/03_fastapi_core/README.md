---
title: "Основи FastAPI: ендпоінти, параметри, Pydantic і Depends"
description: "Основи FastAPI по порядку: що це таке, параметри шляху і запиту, тіло запиту, відповіді й помилки, документація, Depends і APIRouter. З прикладами й виводом."
---

# Основи FastAPI: ендпоінти, параметри, Pydantic і Depends

**Коротко.** FastAPI читає підпис твоєї функції й сам робить решту: дістає параметри із запиту, перевіряє їх за типами, перетворює відповідь на JSON і будує документацію `/docs`. Ця частина розбирає кожну з цих дій окремим розділом.

Як FastAPI перетворює звичайну функцію з анотаціями типів на HTTP-ендпоінт: звідки береться кожен параметр, хто і коли його перевіряє, як ендпоінт отримує ресурси й звідки береться документація.

## Що болить без фреймворку { #pains }

Уяви, що API нотаток Дмитро пише на чистому Python, без фреймворку, як у [Частині I](../01_http_and_rest/README.md). Тарас уже читає з нього нотатки у своєму застосунку. Працює. Але вже на третьому ендпоінті з'являються три болі:

1. **Десять рядків перед першим рядком справи.** Кожен ендпоінт починається однаково: дістати `limit` з рядка запиту, перетворити на `int`, перевірити межі, на помилку повернути `400` з текстом. Те саме для `note_id`, те саме для тіла. Скопіював у п'ять місць, в одному забув перевірку, і `limit=-1` дійшов до бази.
2. **Документація бреше.** Ти додав параметр `done`, а README і колекцію Postman оновити забув. Тарас дізнається про `done` з коду або ніяк.
3. **Кожна функція сама дістає свої ресурси.** З'єднання з базою, поточного користувача, налаштування кожен ендпоінт бере з глобальної змінної. У тесті їх не підміниш, а закрити з'єднання хтось та й забуде.

Ця частина закриває їх по черзі. Перший біль — розділи 2–4: типи в підписі функції замість ручного розбору. Другий — розділ 5: опис API будується з того самого підпису, тож розійтися з кодом не може. Третій — розділи 6–7: `Depends`. Коли файл виросте до 800 рядків, з'явиться четвертий біль, і його закриває розділ 8.

## Ментальна модель { #mental-model }

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

Схема за посиланням намальована на новинному агрегаторі, більшому проєкті книги. Для нотаток шлях запиту той самий: заміни подумки «новину» на «нотатку».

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

1. **[Що таке FastAPI і навіщо він потрібен: простий приклад](what_is_fastapi.md)** — *що це взагалі?* Starlette + Pydantic + uvicorn, `fastapi dev`, шлях запиту від мережі до функції.
2. **[FastAPI: path і query параметри, різниця на прикладах](path_and_query.md)** — *як читати адресу?* `/notes/{note_id}`, `?limit=5`, `Path`, `Query`, `Literal`, порядок маршрутів, модель для фільтрів.
3. **[Тіло запиту у FastAPI: Pydantic BaseModel і помилка 422](request_body.md)** — *як прийняти документ?* Від ручного `json.loads` до Pydantic-моделі: усі помилки разом, вкладені моделі, `PATCH`.
4. **[FastAPI response_model, статус коди й HTTPException](responses_and_errors.md)** — *що віддати назад?* Модель відповіді як фільтр, `201` і `204`, `HTTPException`, свій обробник винятків.
5. **[OpenAPI](openapi.md)** — *як усе це стає документацією?* `/docs`, `/openapi.json`, `summary`, `tags`, `responses`.
6. **[Що таке Dependency Injection: Depends у FastAPI](dependencies.md)** — *як ендпоінт отримує ресурси?* Спільні параметри, класи, дерево залежностей, `yield`, підміна в тестах.
7. **[FastAPI lifespan і Depends з yield: коли що закривається](dependencies_lifecycle.md)** — *коли саме живе залежність?* `scope`, `lifespan`, lifespan-залежності, `max_concurrency`.
8. **[Структура проєкту FastAPI: APIRouter, папки і модулі](routers.md)** — *як розкласти застосунок на файли?* Роутери, префікси, теги, перевірка доступу на весь роутер.

Розділи 1–6 — основа, без якої не обійтись у [туторіалі](../tutorials/README.md). 7 і 8 знадобляться, щойно застосунок піде в роботу чи виросте.

Усі приклади цієї частини — той самий API нотаток, який Дмитро будує в маршруті [«Zero to Hero: нотатки»](../notes_tutorial/index.md): `Note` з полями `id`, `title`, `done`, адреси `/notes` і `/notes/{note_id}`. Маршрут показує, *як* скласти застосунок крок за кроком; ця частина — *чому* кожна деталь працює саме так. Новини з'являються лише наприкінці розділів, у підрозділі «Далі, у новинах»: та сама ідея на більшому проєкті. Якщо ти ще не дійшов до новин, його можна пропустити.

Перші розділи йдуть за схемою «**спершу — простий Python** → **проблема** → **як це вирішує FastAPI**»: та сама задача без фреймворку, потім що в ній болить, потім що саме фреймворк узяв на себе. У кожному розділі є питання «Подумай»: спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Розділи { #chapters }

| Розділ | Що там | У маршруті нотаток | Далі, у новинах |
|---|---|---|---|
| [Що таке FastAPI і навіщо він потрібен: простий приклад](what_is_fastapi.md) | Starlette + Pydantic + uvicorn; шлях запиту від сокета до функції | [1. Перший API: запуск](../notes_tutorial/01_first_api.md) | [крок 1](../tutorials/01_fastapi_basics/index.md) |
| [FastAPI: path і query параметри, різниця на прикладах](path_and_query.md) | `Path`, `Query`, `Annotated`, `Literal`, списки, порядок маршрутів, модель параметрів | [2. GET: один запис, 404 і пошук](../notes_tutorial/02_reading.md) | `GET /api/news`, `GET /api/news/search` |
| [Тіло запиту у FastAPI: Pydantic BaseModel і помилка 422](request_body.md) | Pydantic-модель у тілі, `422` з `loc`, вкладені моделі, `PATCH` з `exclude_unset` | [3. POST: створюємо запис](../notes_tutorial/03_writing.md), [4. CRUD: PATCH і DELETE](../notes_tutorial/04_crud.md) | `POST /api/scrape`, `PATCH /api/news/{news_id}` |
| [FastAPI response_model, статус коди й HTTPException](responses_and_errors.md) | `response_model`, `201`/`204`, `HTTPException`, `exception_handler` | [3. POST: створюємо запис](../notes_tutorial/03_writing.md#response-model), [4. CRUD: PATCH і DELETE](../notes_tutorial/04_crud.md) | `NewsOut`, `409` для дубліката, обробник `LLMError` |
| [Документація FastAPI: Swagger /docs і OpenAPI](openapi.md) | звідки береться `/openapi.json`; `summary`, `description`, `tags`, `responses`; `/docs` і `/redoc` | [5. Валідація: Field і Query](../notes_tutorial/05_rules_docs.md) | `/docs` агрегатора |
| [Що таке Dependency Injection: Depends у FastAPI](dependencies.md) | спільні параметри, інтеграція з OpenAPI, класи, дерево й кеш на запит, `dependencies=[...]`, `yield`, `dependency_overrides` | [6. Depends: спільна перевірка](../notes_tutorial/06_dependencies.md) | `StoreDep`, `RowDep`, `AdminDep`, тести |
| [FastAPI lifespan і Depends з yield: коли що закривається](dependencies_lifecycle.md) | `scope="function"`, `lifespan`, `Depends(scope="lifespan")`, `max_concurrency` | [7. Проєкт з кількох файлів](../notes_tutorial/07_project.md), [10. SQLAlchemy ORM: моделі й сесія](../notes_tutorial/10_orm.md) | `SessionDep` з `COMMIT` до відповіді |
| [Структура проєкту FastAPI: APIRouter, папки і модулі](routers.md) | роутери, `prefix`, `tags`, залежності роутера, `include_router` | [7. Проєкт з кількох файлів](../notes_tutorial/07_project.md) | [Лаба 8](../labs/lab_08_api_routers.md) |
| [FastAPI vs Django vs Flask: що обрати для свого проєкту](fastapi_flask_django.md) | той самий API на трьох фреймворках; ASGI і WSGI; як обрати; код — `examples/frameworks_compared` | — | — |
| [FastAPI vs Django REST Framework: той самий API двічі](fastapi_vs_drf.md) | той самий API нотаток на обох; що чому відповідає; як обрати; код — `examples/fastapi_vs_drf` | [23. Django чи FastAPI](../notes_tutorial/django_or_fastapi.md) | — |

Версії, на яких перевірено приклади: FastAPI 0.166–0.168, Pydantic 2.14, uvicorn 0.56–0.57 (розділи 1–6 і 8 — FastAPI 0.168.4, 2026-12-24). Нижня межа в `requirements.txt` кроку 2 — `fastapi>=0.166` (Python 3.11+); що нового у FastAPI 0.163–0.166 — [довідник](../reference/whats_new.md).

## Чого FastAPI не вирішить { #limits }

FastAPI забирає рутину на межі HTTP. Але решту роботи ти робиш сам:

- **Бази, міграцій, адмінки й входу в FastAPI немає.** Django дає їх одразу, а тут ти обираєш і з'єднуєш їх сам: [Частина V](../05_databases/README.md), [Частина VIII](../08_security/README.md).
- **Перевіряється форма запиту, а не правила між записами.** Що назва нотатки не довша за 100 символів, FastAPI перевірить. Що нотатка з такою назвою вже є в базі, знає лише база й твій код (`409`).
- **`async def` не робить код неблокуючим.** Виклик `requests.get` всередині `async def` зупиняє весь сервер: [Частина IV](../04_async/README.md).
- **OpenAPI описує лише те, що ти написав.** Якщо ендпоінт повертає `404`, а `responses={404: ...}` ти не вказав, у документації цього `404` не буде.
- **Перевірити дані, які прийшли не через HTTP, FastAPI не може:** рядок бази, відповідь іншого сервісу, вивід LLM. Для них потрібен Pydantic напряму: [Частина III](../02_typing_and_pydantic/README.md).

## На практиці — Zero to Hero { #practice }

- Маршрут нотаток — [розділи 1–7](../notes_tutorial/01_first_api.md): від першого ендпоінта до проєкту з файлів з `APIRouter`; висновки — у [розділі 23](../notes_tutorial/django_or_fastapi.md).

Далі, коли нотатки вже позаду, — ті самі ідеї в новинному агрегаторі:

- [Крок 1. Перший API на FastAPI](../tutorials/01_fastapi_basics/index.md) — `steps/01_fastapi_basics`
- [Крок 3. База даних](../tutorials/03_sqlalchemy_alembic/index.md) — залежність `get_store` поступається сесії бази
- [Крок 8. Безпека](../tutorials/08_security/index.md) — залежність `AdminDep` перевіряє JWT

Далі: [Що таке FastAPI і навіщо він потрібен: простий приклад](what_is_fastapi.md) — як звичайна функція стає ендпоінтом; на цьому стоять усі наступні розділи.

**Офіційна документація:** [Tutorial — User Guide](https://fastapi.tiangolo.com/uk/tutorial/) — офіційний порядок тем; [Reference](https://fastapi.tiangolo.com/reference/) — усі класи й параметри.
