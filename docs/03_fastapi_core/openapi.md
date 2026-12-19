# OpenAPI: опис API з коду

## Спершу — простий Python { #plain-python }

Без фреймворку документацію пишуть окремо від коду: у README, у вікі чи словником поруч:

```python title="plain_docs.py"
# Документація окремо від коду — словником або в README
DOCS = {
    "GET /books": {"limit": "ціле число 1–100, за замовчуванням 10"},
}


def list_books(limit: int = 10) -> tuple[int, object]:
    if not 1 <= limit <= 50:              # межу змінили на 50, а DOCS забули
        return 400, {"error": "limit від 1 до 50"}
    return 200, []


print("документація:", DOCS["GET /books"]["limit"])
print("клієнт вірить документації, просить limit=60 ->", *list_books(60))
```

```text
документація: ціле число 1–100, за замовчуванням 10
клієнт вірить документації, просить limit=60 -> 400 {'error': 'limit від 1 до 50'}
```

Код і опис — два різні місця. Змінили одне, забули друге, і клієнт отримує помилку на запит, який документація дозволяє.

## Проблема { #problem }

Клієнту API треба знати контракт: адреси, методи, параметри, формат тіла, можливі відповіді. Документ, написаний вручну, застаріває з першою зміною коду, як `DOCS` вище. А без машинного опису не згенерувати клієнта, не імпортувати API в Postman, не перевірити контракт у CI.

## Як це вирішує FastAPI { #solution }

Межу пишуть **один раз** — у коді: `limit: Annotated[int, Query(ge=1, le=50, description="скільки книг віддати")] = 10`. FastAPI сам кладе її в опис API:

```json
{"name": "limit", "in": "query", "required": false,
 "schema": {"type": "integer", "maximum": 50, "minimum": 1, "description": "скільки книг віддати",
            "default": 10, "title": "Limit"},
 "description": "скільки книг віддати"}
```

Змінив `le=50` — змінився і опис. Розійтися їм нема як.

## Ментальна модель { #mental-model }

**OpenAPI** — стандарт машинного опису HTTP API у JSON чи YAML. FastAPI не просить писати його окремо: він **збирає опис з того, що вже є в коді**, і віддає за адресою `/openapi.json`. Swagger UI (`/docs`) і ReDoc (`/redoc`) — лише дві «читалки» цього JSON.

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph CODE ["код"]
        direction TB
        R["маршрути<br>метод + шлях"]
        T["типи параметрів<br>Query, Path"]
        M["моделі Pydantic<br>Field(description=)"]
        D["summary, tags,<br>docstring, responses"]
    end
    J["/openapi.json"]
    CODE --> J
    J --> S["/docs<br>Swagger UI"]
    J --> RD["/redoc"]
    J --> PM["Postman,<br>генератори клієнтів"]

    class R,T,M,D step
    class J warning
    class S,RD,PM success
```

## Що звідки береться { #mapping }

| У коді | В OpenAPI | Приклад |
|---|---|---|
| `FastAPI(title=, version=, description=)` | `info` | `"title": "news_hub API"` |
| `@app.post("/books")` | `paths./books.post` | — |
| `summary="..."` | `summary` операції | без нього — з назви функції: `read_book` → `Read Book` |
| docstring функції | `description` операції (Markdown) | — |
| `tags=["books"]`, `openapi_tags=[...]` | групи в `/docs` | `news`, `scrape`, `system` у News Hub |
| параметри функції | `parameters` з `in: path/query/header` і `schema` | `{'type': 'integer', 'title': 'Book Id'}` |
| модель тіла | `requestBody` → `$ref` на схему | `#/components/schemas/Book` |
| `Field(min_length=, ge=, description=)` | `minLength`, `minimum`, `description` у схемі | — |
| `status_code=201` | код успішної відповіді | `'201'` |
| `responses={409: {...}}` | додаткові відповіді | `'409'` |
| будь-яка валідація | відповідь `422` з `HTTPValidationError` | додається сама |
| назва функції + шлях + метод | `operationId` | `create_book_books_post` |

## Мінімальний приклад { #minimal }

```python title="ex_openapi.py"
from fastapi import FastAPI
from pydantic import BaseModel, Field

app = FastAPI(title="Books API", version="1.0.0",
              openapi_tags=[{"name": "books", "description": "Книжки"}])


class Book(BaseModel):
    title: str = Field(min_length=1, description="назва книжки")
    year: int = Field(ge=1450, description="рік видання")


@app.post("/books", status_code=201, tags=["books"], summary="Додати книжку",
          responses={409: {"description": "така книжка вже є"}})
async def create_book(book: Book) -> Book:
    """Додає книжку. **Markdown** у docstring стає описом у /docs."""
    return book


@app.get("/books/{book_id}", tags=["books"])
async def read_book(book_id: int) -> Book:
    return Book(title="Dune", year=1965)
```

```python
s = TestClient(app).get("/openapi.json").json()
op = s["paths"]["/books"]["post"]
print(op["summary"], "|", op["description"], "|", op["operationId"])
print(sorted(op["responses"]), op["requestBody"]["content"]["application/json"]["schema"])
print(s["paths"]["/books/{book_id}"]["get"]["summary"], s["paths"]["/books/{book_id}"]["get"]["parameters"][0]["schema"])
print(s["components"]["schemas"]["Book"])
```

```text
Додати книжку | Додає книжку. **Markdown** у docstring стає описом у /docs. | create_book_books_post
['201', '409', '422'] {'$ref': '#/components/schemas/Book'}
Read Book {'type': 'integer', 'title': 'Book Id'}
{'properties': {'title': {'type': 'string', 'minLength': 1, 'title': 'Title', 'description': 'назва книжки'}, 'year': {'type': 'integer', 'minimum': 1450.0, 'title': 'Year', 'description': 'рік видання'}}, 'type': 'object', 'required': ['title', 'year'], 'title': 'Book'}
```

- Відповідь `422` з'явилась сама, бо в ендпоінта є що перевіряти.
- `responses={409: ...}` лише **описує** відповідь. Повернути `409` код мусить сам (`raise HTTPException(409, ...)`): OpenAPI не перевіряє, що сервер робить те, що описано.
- Обмеження `Field` стали частиною схеми (`minLength`, `minimum`). Їх бачить клієнт і генератор клієнтів.

## У News Hub { #news-hub }

Опис агрегатора на [кроці 1](../tutorials/01_fastapi_basics/openapi_and_postman.md): 6 операцій у трьох групах, 7 схем.

```text
GET    /api/news          ['news'] Список новин
DELETE /api/news          ['news'] Видалити всі новини
POST   /api/scrape        ['scrape'] Зібрати новини
...
['HTTPValidationError', 'NewsItem', 'PageResult', 'ScrapeReport', 'ScrapeRequest', 'Stats', 'ValidationError']
```

Тут `summary` задано всім операціям (`"Видалити всі новини"`), а повний опис — `description=...` у кожному декораторі. Без `summary` FastAPI зробив би його з назви функції: `delete_all_news` → `Delete All News`. Для API, який читають люди, варто задавати `summary` усім операціям.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| ендпоінт повертає `dict` без моделі й анотації | у `/docs` відповідь «string» або порожня схема | `response_model=` або `-> Model` |
| `HTTPException(404)` у коді, але не в `responses` | клієнт не знає, що буває `404` | `responses={404: {"description": ...}}` |
| однакові назви функцій у різних модулях | дублікати `operationId`, попередження і плутанина в згенерованих клієнтах | унікальні назви або `operation_id=` |
| опис полів у коментарях, а не в `Field(description=)` | `/docs` їх не показує | `Field(description=...)` |

## Налагодження { #debugging }

- `/openapi.json` у браузері або `app.openapi()` у Python показує, як FastAPI зрозумів код. Коли `/docs` виглядає не так, як очікуєш, шукай причину там.
- `app.openapi_schema = None` скидає кешований опис після змін маршрутів у тій самій сесії Python (наприклад, у ноутбуці).

## Безпека { #security }

- `/docs` показує **усі** ендпоінти, зокрема службові. Для API, який не має бути публічним, вимкни документацію: `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)`, або закрий її за nginx.
- Опис — не захист: те, що ендпоінта немає в `/docs` (`include_in_schema=False`), не робить його недоступним.

## Питання { #questions }

1. Звідки береться summary операції, якщо його не задано?
2. Ти описав `responses={409: ...}`. Чи поверне сервер `409` сам?
3. Чому в схемі `Book` є `minLength: 1`?
4. Як прибрати `/docs` з робочого сервера?

??? success "Відповіді"

    1. З назви функції: `read_book` → `Read Book`.
    2. Ні, це лише опис. Код має сам підняти `HTTPException(409, ...)`.
    3. З `Field(min_length=1)`: обмеження Pydantic переходять у JSON Schema.
    4. `FastAPI(docs_url=None, redoc_url=None, openapi_url=None)` або закрити адреси на проксі.

## Що далі { #next }

[Залежності: `Depends`](dependencies.md) — як ендпоінт отримує ресурси й перевірки, не створюючи їх сам, і чому їхні параметри теж з'являються в `/docs`.

**Джерела:** [OpenAPI Specification](https://spec.openapis.org/oas/latest.html); FastAPI — [Metadata and Docs URLs](https://fastapi.tiangolo.com/tutorial/metadata/), [Path Operation Configuration](https://fastapi.tiangolo.com/tutorial/path-operation-configuration/), [Additional Responses in OpenAPI](https://fastapi.tiangolo.com/advanced/additional-responses/).
