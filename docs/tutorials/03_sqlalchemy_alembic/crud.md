---
title: "CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409"
description: "CRUD операції у FastAPI із SQLAlchemy: створити, прочитати, змінити, видалити, коди 201, 204, 404, 409 і 422, PATCH з exclude_unset, IntegrityError."
---

# CRUD у FastAPI і SQLAlchemy: коди 201, 404 і 409

**Коротко.** CRUD – це чотири дії із записом: створити, прочитати, змінити, видалити. Для API важливі точні коди: `201` після створення, `204` після видалення, `404`, якщо запису немає, `409`, якщо такий уже є. У `PATCH` бери `exclude_unset=True`, щоб змінити лише надіслані поля.

> Крок 3 · розділ 5 з 6. Код: [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py), [`postman/news_hub.postman_collection.json`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/postman/news_hub.postman_collection.json).
> Теорія: [Коди статусу](../../01_http_and_rest/status_codes.md), [HTTP-методи](../../01_http_and_rest/http_methods.md).

> **Що ти винесеш з цього розділу.** Ти додаси до API роботу з однією новиною: створити, прочитати, змінити, видалити. Це скорочено називають **CRUD** (Create, Read, Update, Delete). Ти навчишся відповідати точними кодами `201`, `404`, `409`, `204`, `422`, винесеш «знайди або 404» в одну залежність і розберешся, чому `PATCH` має змінювати лише передані поля. А наприкінці повториш досліди з огляду кроку й побачиш, що новини більше не зникають.

## Задача { #task }

У кожної новини тепер є `id`. Це відкриває двері, які в кроці 2 були зачинені. API має вміти працювати з **однією** новиною: додати вручну, прочитати, змінити заголовок чи категорію, видалити.

І відповідати треба правильними кодами. Клієнт — мобільний застосунок чи бот — не читає текст помилки, як людина. Він дивиться на код і вирішує, що робити: показати новину, сказати «такої немає» чи «така вже є».

??? question "Подумай: клієнт намагається створити новину з `url`, який уже є в базі. Запит правильний за формою. Яким кодом відповісти: `400`, `422` чи `409`?"
    `409 Conflict`. Дані правильні (тому не `422`), запит зрозумілий (тому не `400`). Але він **суперечить стану бази**: такий `url` уже зайнято. Клієнт, побачивши `409`, знає: «не повторюй, така новина вже є».

Ось повний план, який ми реалізуємо:

| Дія | Метод і шлях | Успіх | Помилки |
|---|---|---|---|
| створити | `POST /api/news` | `201` + новина з `id` | `422` — не пройшла `NewsItem`; `409` — такий `url` уже є |
| прочитати | `GET /api/news/{news_id}` | `200` | `404`; `422` — `news_id` не число |
| змінити | `PATCH /api/news/{news_id}` | `200` | `404`, `422` |
| видалити | `DELETE /api/news/{news_id}` | `204`, без тіла | `404` |
| список, пошук | `GET /api/news`, `GET /api/news/search?q=` | `200` | `422` |

## Ідея: картка за номером { #idea }

В архіві з [огляду кроку](index.md#idea) з карткою можна зробити чотири речі: завести нову, подивитися, виправити, викинути. Для трьох з них архіваріусу потрібен **номер картки**. І для всіх трьох перший крок однаковий: знайти картку на полиці. Немає картки — немає про що говорити.

??? question "Подумай: три ендпоінти (`GET`, `PATCH`, `DELETE` з `{news_id}`) починаються однаково: знайти новину, а якщо її немає — `404`. Де цей спільний шматок має жити, щоб не повторювати його тричі?"
    У **залежності**. FastAPI виконає її перед ендпоінтом. Залежність або поверне знайдений рядок, або кине `HTTPException(404)`, і до ендпоінта справа не дійде. Ендпоінт отримує вже гарантовано наявну новину.

## Зміна 1: «знайди або `404`» — одна залежність { #row-dep }

Цю спільну частину винесено в залежність `get_news_or_404`. Як FastAPI її викликає і що означає `Annotated[…, Depends(…)]` — у [попередньому розділі](endpoint_inputs.md#by-hand).

```python title="news_hub/api.py (фрагмент)"
async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]


@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина за id",
         description=GET_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def get_news(row: RowDep) -> NewsRow:
    return row
```

Що тут відбувається:

- `news_id` у залежності — це параметр **шляху** типу `int` (`Path(description=...)` лише додає опис для `/docs`): FastAPI бере його з `/api/news/{news_id}`, бо ім'я збігається з тим, що в шляху. `/api/news/abc` → `422` з `loc: ["path", "news_id"]`, до бази запит не доходить.
- `repo: RepoDep` — залежність сама просить репозиторій. Залежності можуть мати свої залежності.
- `RowDep = Annotated[NewsRow, Depends(get_news_or_404)]` — коротке ім'я для «новина, знайдена за `news_id`, або `404`».
- `responses={404: ...}` — лише опис для `/docs`; сам `404` дає `HTTPException`. `NEWS_NOT_FOUND` (функція `error_doc` у тому ж файлі) — опис і приклад тіла відповіді `{"detail": "новини 42 немає"}`, спільні для всіх ендпоінтів з `{news_id}`. `summary` і `description=GET_NEWS_DOC` (рядок Markdown над декоратором) — заголовок і повний опис операції в `/docs`.
- Ендпоінт `get_news` — один рядок: усю роботу зробила залежність.

??? question "Подумай: клієнт питає `GET /api/news/abc`. Чи викличеться `repo.get`?"
    Ні. FastAPI спершу перетворює `"abc"` на `int` і не може цього зробити. Він відповідає `422` з `loc: ["path", "news_id"]` ще до виклику залежності. До бази запит не доходить. Відповідь побачиш [нижче](#result).

## Зміна 2: `POST /api/news` — `201`, `422`, `409` { #create }

!!! tip "Інтерактивна схема"
    [Сесія бази на запит: SELECT, INSERT, COMMIT / ROLLBACK, міграція](../../interactive/db_session_flow.html){ target=_blank }

Новину можна додати вручну. Але вона має пройти **ту саму перевірку**, що й новини з парсера. Інакше через API в базу потрапило б те, що парсер відкинув би.

```python title="news_hub/api.py (фрагмент)"
class NewsCreate(BaseModel):
    """Тіло POST /api/news — як сирий рядок парсера; перевіряє NewsItem."""
    title: str
    url: str
    published_time: str = ""


@app.post("/api/news", response_model=NewsOut, status_code=status.HTTP_201_CREATED, tags=["news"],
          summary="Додати новину вручну", description=CREATE_NEWS_DOC, responses={409: NEWS_EXISTS})
async def create_news(body: NewsCreate, repo: RepoDep) -> NewsRow:
    """Додати новину вручну. Перевірка — та сама модель NewsItem, що й для парсера."""
    try:
        item = NewsItem.from_raw({"title": body.title, "url": body.url, "category": "",
                                  "description": "", "datetime": body.published_time})
    except ValidationError as error:
        raise HTTPException(422,
                            detail=error.errors(include_url=False, include_context=False)) from error
    try:
        return await repo.create(item)
    except IntegrityError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"новина з url {item.url} уже є") from error
```

Запит проходить чотири рубежі. На кожному може зупинитися зі своїм кодом:

| Крок | Що відбувається | Код |
|---|---|---|
| `NewsCreate` | тіло — три рядки, як сирий рядок парсера | `422`, якщо тіло не JSON-об'єкт з `title` і `url` |
| `NewsItem.from_raw` | **та сама перевірка, що для парсера**: довжина заголовка, домен rbc.ua; мова, джерело й категорія виводяться з URL | `422` з помилками `NewsItem` |
| `repo.create` → `flush` | `INSERT` у межах транзакції | `201` |
| `IntegrityError` | база відхилила дублікат `url` | `409` |

Ще два слова про коди. `status_code=201` — успішне створення ресурсу, а не просто `200`. `409 Conflict` — запит правильний, але суперечить стану бази.

Перехопити `IntegrityError` в ендпоінті можна лише тому, що `repo.create` робить `flush()`: `INSERT` іде в базу тут і зараз, а не під час COMMIT у `get_db` ([розділ 3](session_per_request.md#flush)).

??? question "Подумай: заголовок `Коротко` і `url` з `example.com`. Перевірку `NewsItem` тут запускаємо вручну, а не через FastAPI. Чи буде відповідь `422` такою самою, як автоматичний `422` FastAPI?"
    Майже, але не зовсім:

    ```text
    422 {'detail': [{'type': 'string_too_short', 'loc': ['title'], 'msg': 'String should have at least 10 characters', 'input': 'Коротко'}, {'type': 'value_error', 'loc': ['url'], 'msg': 'Value error, очікуємо новину з rbc.ua', 'input': 'https://example.com/ukr/news/x.html'}]}
    ```

    Перевірка `NewsItem` іде вручну, тож `422` тут має трохи іншу форму, ніж автоматичний: у `loc` немає `"body"`. FastAPI додає `"body"` сам, коли перевіряє тіло. Ми ж передаємо в `HTTPException` помилки Pydantic як є. Обидві помилки — заголовок і домен — прийшли разом: Pydantic перевіряє всі поля, а не зупиняється на першій.

## Зміна 3: `PATCH` — лише передані поля { #patch }

`PATCH` — це часткова зміна: клієнт надсилає лише те, що хоче змінити. `{"category": "Економіка"}` означає «зміни категорію, а заголовок не чіпай».

??? question "Подумай: модель тіла має два необов'язкові поля, `title` і `category`, обидва зі значенням за замовчуванням `None`. Клієнт надіслав лише `category`. Як відрізнити «заголовок не передали» від «заголовок передали як `null`»?"
    За значенням ніяк: в обох випадках `body.title is None`. Але Pydantic пам'ятає, **які поля прийшли в тілі**. `model_dump(exclude_unset=True)` повертає лише їх. Це й відрізняє «не передали» від «передали».

Ось модель і ендпоінт:

```python title="news_hub/api.py (фрагмент)"
class NewsPatch(BaseModel):
    """PATCH: лише ті поля, які передали."""
    title: str | None = Field(None, min_length=10, max_length=300)
    category: str | None = Field(None, min_length=2, max_length=100)

    @field_validator("title", "category")
    @classmethod
    def not_null(cls, value: str | None) -> str:
        """Явний null — не «не змінювати», а спроба стерти обов'язкове поле: 422, а не 500 з NewsOut.
        Значення за замовчуванням валідатор не бачить, тож пропущене поле лишається непереданим."""
        if value is None:
            raise ValueError("поле не може бути null; не хочеш міняти — не передавай його")
        return value


@app.patch("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Змінити новину",
           description=UPDATE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def update_news(body: NewsPatch, row: RowDep) -> NewsRow:
    """Змінити заголовок і/або категорію; поля, яких немає в тілі, не чіпаємо."""
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(row, field, value)
    return row
```

Рядок за рядком:

1. `title`, `category` — обидва необов'язкові, з тими самими обмеженнями довжини, що й у таблиці та `NewsItem`.
2. `not_null` — валідатор: явний `null` для цих полів заборонено. Чому — нижче.
3. `row: RowDep` — новину вже знайдено, або клієнт уже отримав `404`.
4. `model_dump(exclude_unset=True)` — лише ті поля, що прийшли в тілі.
5. `setattr(row, field, value)` — змінити атрибут об'єкта. Жодного SQL.

`exclude_unset=True` — серце `PATCH`. Перевіримо, що потрапляє в цикл для різних тіл:

```python
from pydantic import ValidationError
from news_hub.api import NewsPatch

for raw in ({"category": "Економіка"}, {"title": None}, {}):
    try:
        body = NewsPatch.model_validate(raw)
        print(raw, "→", body.model_dump(exclude_unset=True), "| без exclude_unset:", body.model_dump())
    except ValidationError as error:
        print(raw, "→ 422:", error.errors()[0]["msg"])
```

??? question "Подумай: що надрукує цей код для кожного з трьох тіл?"
    ```text
    {'category': 'Економіка'} → {'category': 'Економіка'} | без exclude_unset: {'title': None, 'category': 'Економіка'}
    {'title': None} → 422: Value error, поле не може бути null; не хочеш міняти — не передавай його
    {} → {} | без exclude_unset: {'title': None, 'category': None}
    ```

    Без `exclude_unset` `PATCH {"category": …}` записав би в заголовок `None`. А порожнє тіло `{}` нічого не змінює — і це правильно.

`UPDATE` ендпоінт не пише: після `setattr` сесія знає, що рядок змінено, і `commit()` у `get_db` відправить `UPDATE` ([розділ 3](session_per_request.md#get-db)).

??? question "Подумай: навіщо валідатор `not_null`? Без нього `{"title": null}` пройде перевірку тіла — тип `str | None` дозволяє `None`. Що станеться далі?"
    `setattr(row, "title", None)`, а потім відповідь `NewsOut` вимагає `title: str`. Падає вже **відповідь**, і клієнт отримує `500`, а не `422`. Деталі — у попередженні нижче.

!!! warning "Навіщо `not_null`: без нього `PATCH {"title": null}` → `500`, а не `422`"
    **Явний** `null` вважається «переданим» полем, і `exclude_unset` його лишає. `Field(None, min_length=10)` не перевіряє `None` — тип `str | None` його дозволяє. Без валідатора далі було б `setattr(row, "title", None)`, а відповідь `NewsOut` вимагає `title: str`:

    ```text
    PATCH null 500 'Internal Server Error'
    ```

    ```text
    fastapi.exceptions.ResponseValidationError: 1 validation error:
      {'type': 'string_type', 'loc': ('response', 'title'), 'msg': 'Input should be a valid string', 'input': None}
    ```

    Те саме з `{"category": null}`. Дані не псуються: виняток виникає до COMMIT, `get_db` робить ROLLBACK, і наступний `GET` показує старий заголовок (і на PostgreSQL, і на SQLite). Але клієнт отримує `500` замість `422` з поясненням. Так поводилася перша версія кроку, без `not_null`; повний розбір — вправа в [контрольній точці](checkpoint.md#find-bug-patch). Валідатор не чіпає пропущені поля: значення за замовчуванням Pydantic не перевіряє, тому `{}` і `{"category": …}` працюють, як раніше.

## Зміна 4: `DELETE` — `204` без тіла { #delete }

```python title="news_hub/api.py (фрагмент)"
@app.delete("/api/news/{news_id}", status_code=status.HTTP_204_NO_CONTENT, tags=["news"], summary="Видалити новину",
            description=DELETE_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def delete_news(row: RowDep, repo: RepoDep) -> Response:
    await repo.delete(row)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
```

??? question "Подумай: що повернути клієнту після видалення? Видалену новину, `{"ok": true}` чи нічого?"
    Нічого. `204 No Content` означає «зроблено, і тіла немає». Тому ендпоінт повертає порожню `Response`, а не словник. Клієнту не потрібні дані того, чого вже немає.

Зверни увагу на дві залежності: `RowDep` і `RepoDep`. Вони отримують ту саму сесію ([розділ 3](session_per_request.md#get-db)): знайти й видалити — одна транзакція.

Поруч лишився `DELETE /api/news` з кроку 2 — очистити все. Тепер це `DELETE FROM news RETURNING id`, а відповідь — `{"deleted": N}`.

## Пошук: `GET /api/news/search` { #search }

```python title="news_hub/api.py (фрагмент)"
@app.get("/api/news/search", response_model=list[NewsOut], tags=["news"], summary="Пошук у заголовках",
         description=SEARCH_NEWS_DOC)
async def search_news(
    repo: RepoDep,
    q: Annotated[str, Query(min_length=2, max_length=60, description="слово або частина слова")],
    limit: Annotated[int, Query(ge=1, le=100, description="скільки новин віддати")] = 20,
) -> list[NewsRow]:
    """Оголошено ДО `/api/news/{news_id}`: інакше «search» потрапив би в news_id і отримав 422."""
    return await repo.search(q, limit)
```

??? question "Подумай: що станеться, якщо оголосити `/api/news/search` **після** `/api/news/{news_id}`?"
    FastAPI перевіряє маршрути в порядку оголошення. `/api/news/search` підходить під шаблон `/api/news/{news_id}`, тож FastAPI спробував би прочитати `"search"` як `news_id: int` і відповів би `422`. Тому пошук оголошено раніше.

- `q` — від 2 до 60 символів; порожній чи надто довгий пошук відсічено до SQL (`422`).
- `limit` — від 1 до 100.

Як пошук побудовано крок за кроком (параметри, SQL, порядок маршрутів) — [розібраний приклад у контрольній точці](checkpoint.md#worked-example).

## Результат: CRUD на справжньому сервері { #result }

PostgreSQL 16, після двох зборів знімка й однієї доданої новини ([розділ 2](repository.md#id-gaps)). Пройдемо повне коло: створити, створити вдруге, змінити, прочитати, видалити, прочитати знову:

```python
row = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                  "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html",
                                  "published_time": "14:00"})
news_id = row.json()["id"]
print("POST  ", row.status_code, {key: row.json()[key] for key in ("id", "lang", "category", "published_time")})

again = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                    "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("POST  ", again.status_code, again.json())

patched = api.patch(f"/api/news/{news_id}", json={"category": "Економіка"})
print("PATCH ", patched.status_code, patched.json()["category"], "|", patched.json()["title"])
print("GET   ", api.get(f"/api/news/{news_id}").json()["category"])

deleted = api.delete(f"/api/news/{news_id}")
print("DELETE", deleted.status_code, repr(deleted.text))
missing = api.get(f"/api/news/{news_id}")
print("GET   ", missing.status_code, missing.json())
```

??? question "Подумай: які коди й поля надрукує кожен рядок? Зокрема: які `lang`, `category` і `published_time` отримає перша новина, якщо в тілі їх немає?"
    ```text
    POST   201 {'id': 338, 'lang': 'uk', 'category': 'Новини', 'published_time': '14:00:00'}
    POST   409 {'detail': 'новина з url https://www.rbc.ua/ukr/news/nbu-rate-778.html уже є'}
    PATCH  200 Економіка | НБУ залишив облікову ставку без змін
    GET    Економіка
    DELETE 204 ''
    GET    404 {'detail': 'новини 338 немає'}
    ```

Що видно з результату:

- `lang`, `category` і `published_time` у тілі не передавали: їх вивів `NewsItem` з URL і рядка `"14:00"`, як для новин з парсера.
- `id` — 338: попередній був 337 (див. [дірки в `id`](repository.md#id-gaps)).
- `PATCH` змінив категорію й не зачепив заголовок.
- `GET` після `PATCH` — **новий запит і нова сесія**, тобто категорія справді в базі, а не лише в пам'яті об'єкта.
- `DELETE` повернув `204` і порожнє тіло `''`.

Ще три помилки — неправильні дані, неіснуюча новина, `id` не число:

```python
for method, path, body in (("PATCH", "/api/news/1", {"title": "Коротко"}),
                           ("PATCH", "/api/news/999", {"category": "Економіка"}),
                           ("GET", "/api/news/abc", None)):
    response = api.request(method, path, json=body)
    print(method, path, body or "", "→", response.status_code, response.json())
```

??? question "Подумай: `PATCH /api/news/999` з правильним тілом. Що перевіряється першим — тіло чи наявність новини? І який буде код?"
    ```text
    PATCH /api/news/1 {'title': 'Коротко'} → 422 {'detail': [{'type': 'string_too_short', 'loc': ['body', 'title'], 'msg': 'String should have at least 10 characters', 'input': 'Коротко', 'ctx': {'min_length': 10}}]}
    PATCH /api/news/999 {'category': 'Економіка'} → 404 {'detail': 'новини 999 немає'}
    GET /api/news/abc  → 422 {'detail': [{'type': 'int_parsing', 'loc': ['path', 'news_id'], 'msg': 'Input should be a valid integer, unable to parse string as an integer', 'input': 'abc'}]}
    ```

    `PATCH /api/news/999` з правильним тілом — `404`, бо тіло пройшло перевірку, а `RowDep` не знайшов рядка. Зверни увагу й на форму `422`: тут тіло перевіряв сам FastAPI, тож у `loc` є `"body"` — на відміну від ручної перевірки в `POST`.

### Розгадка: дані переживають перезапуск { #persistence }

Пора повернутися до історії з [огляду кроку](index.md#problem). Там два процеси кроку 2 бачили різні дані, а перезапуск стирав усе. Повторимо ті самі досліди з кодом кроку 3: два процеси uvicorn на портах 8031 і 8032, обидва з тим самим `DATABASE_URL` (файл SQLite після `alembic upgrade head`).

??? question "Подумай: перший процес зберіг 168 новин. Скільки покаже другий? І скільки покаже перший після перезапуску?"
    ```text
    8031 POST /api/scrape: {'news_saved': 168, 'news_total': 168}
    8031 GET /api/news/count: {'count': 168}
    8032 GET /api/news/count: {'count': 168}
    ```

    Після `Ctrl+C` і нового запуску процесу на 8031:

    ```text
    8031 GET /api/news/count: {'count': 168}
    ```

    Обидва процеси ходять в один архів, і архів пережив перезапуск. Новини тепер у базі, а не в процесі сервера.

Новини можна порахувати навіть **окремою програмою** — без FastAPI, лише через репозиторій (з папки кроку, `DATABASE_URL` — та сама база, PostgreSQL з прикладу вище):

```text
$ python -c "import asyncio; from news_hub.db import SessionFactory; from news_hub.repository import NewsRepository; print(asyncio.run(NewsRepository(SessionFactory()).count()))"
169
```

На тій самій базі PostgreSQL зупинили uvicorn (`Ctrl+C`), запустили знову — `GET /api/news/count` повернув `{"count":169}`. Два процеси uvicorn з тим самим `DATABASE_URL` бачать ті самі новини.

### `/docs` і Postman { #docs }

Операції застосунку з кодами відповідей, як їх описує `/openapi.json`:

```text
GET    /health                ['200']
GET    /api/news              ['200', '422']
DELETE /api/news              ['200']
POST   /api/news              ['201', '409', '422']
GET    /api/news/search       ['200', '422']
GET    /api/news/count        ['200']
GET    /api/news/stats        ['200']
POST   /api/scrape            ['200', '422']
GET    /api/news/{news_id}    ['200', '404', '422']
PATCH  /api/news/{news_id}    ['200', '404', '422']
DELETE /api/news/{news_id}    ['204', '404', '422']
```

`409` і `404` потрапили в опис завдяки `responses={...}` в декораторах. `422` FastAPI додає сам усюди, де є параметри чи тіло для перевірки.

Колекція Postman виросла з 7 до 13 запитів. Після кроку 2 (запити 1–6) іде сценарій CRUD:

- «7. створити новину» зберігає `id` у змінну `newsId`;
- «8. та сама новина вдруге» (`409`);
- «9. змінити категорію»;
- «10. прочитати»;
- «11. видалити» (`204`);
- «12. вже немає» (`404`);
- «13. очистити».

Усього в колекції 18 перевірок `pm.test`.

## Пастка: «`PATCH` стер мені заголовок» { #pitfall }

Хтось «спростив» `update_news` і прибрав `exclude_unset=True`: `for field, value in body.model_dump().items()`.

??? question "Подумай: клієнт надсилає `PATCH {"category": "Економіка"}`. Що станеться із заголовком?"
    `model_dump()` без `exclude_unset` дає `{'title': None, 'category': 'Економіка'}` (запуск вище). Цикл виконає `setattr(row, "title", None)`. Відповідь `NewsOut` вимагає `title: str`, тож клієнт отримає `500`, а зміну категорії буде відкочено разом з усім. Перевірили в копії кроку з `body.model_dump()` (тестовий клієнт, SQLite):

    ```text
    PATCH 500 | GET Новини
    ```

    Категорія лишилася старою, `Новини`: ROLLBACK у `get_db` скасував і `title = None`, і нову категорію.

    **Правило:** у `PATCH` змінюй лише передані поля — `model_dump(exclude_unset=True)`.

## Підсумок і правило { #rule }

1. Код відповіді — частина контракту. `201` — створено, `204` — видалено без тіла, `404` — немає ресурсу, `409` — конфлікт зі станом бази, `422` — неправильні дані.
2. «Знайди або `404`» живе в одній залежності `RowDep`. Ендпоінти отримують уже знайдену новину.
3. Ручна новина проходить ту саму перевірку `NewsItem`, що й новини з парсера. Дублікат `url` ловить база, а код перетворює `IntegrityError` на `409`.
4. `PATCH` змінює лише передані поля (`exclude_unset=True`), а явний `null` відсікає валідатор.
5. Новини живуть у базі: їх бачать усі процеси, і вони переживають перезапуск.

!!! tip "Правило"
    Код відповіді — частина контракту: `201` для створення, `204` для видалення без тіла, `404` — немає ресурсу, `409` — конфлікт зі станом бази, `422` — неправильні дані. Спільну частину ендпоінтів («знайди або `404`») винось у залежність, а в `PATCH` змінюй лише передані поля.

## Перевір себе { #questions }

1. Клієнт надсилає `DELETE /api/news/338` двічі поспіль. Які коди він отримає?
2. Ти додаєш ендпоінт `GET /api/news/latest`. Де його оголосити відносно `/api/news/{news_id}` і чому?
3. Клієнт надсилає `PATCH` з порожнім тілом `{}`. Що зміниться в базі і який код він отримає?
4. Чому в `create_news` помилка `IntegrityError` ловиться навколо `repo.create`, а не навколо всього ендпоінта?

??? success "Відповіді"

    1. Спершу `204`, потім `404`: новини вже немає, і `RowDep` її не знаходить (тестовий клієнт: `DELETE 204 404`).
    2. До `/api/news/{news_id}`, як і `search`: інакше `"latest"` спробують прочитати як `news_id: int`, і клієнт отримає `422`.
    3. Нічого: `model_dump(exclude_unset=True)` порожній, цикл не виконується. Відповідь — `200` з незміненою новиною.
    4. Бо саме там `flush()` відправляє `INSERT`, і база може відхилити дублікат. Вузький `try` перетворює на `409` лише цю ситуацію і не ховає інших помилок.

## Довідка { #reference }

| Дія | Метод і шлях | Успіх | Помилки | Залежності |
|---|---|---|---|---|
| створити | `POST /api/news` | `201` + новина з `id` | `422` (`NewsCreate` / `NewsItem`), `409` | `RepoDep` |
| прочитати | `GET /api/news/{news_id}` | `200` | `404`, `422` | `RowDep` |
| змінити | `PATCH /api/news/{news_id}` | `200` | `404`, `422` | `RowDep` |
| видалити | `DELETE /api/news/{news_id}` | `204`, без тіла | `404` | `RowDep`, `RepoDep` |
| очистити все | `DELETE /api/news` | `200 {"deleted": N}` | — | `RepoDep` |
| список | `GET /api/news` | `200` | `422` | `RepoDep` |
| пошук | `GET /api/news/search?q=` (до `/{news_id}`) | `200` | `422` | `RepoDep` |

| Тіло `PATCH` | `model_dump(exclude_unset=True)` | Результат |
|---|---|---|
| `{"category": "Економіка"}` | `{'category': 'Економіка'}` | змінено лише категорію |
| `{}` | `{}` | нічого не змінено |
| `{"title": null}` | — | `422` від `not_null` |
| `{"title": "Коротко"}` | — | `422`, `string_too_short`, `loc: ['body', 'title']` |

**Далі:** [Alembic міграції: upgrade, downgrade і PostgreSQL](alembic.md). CRUD працює, але таблиця `news` у базі взялася не сама. Наступне питання — хто її створює і як змінювати її потім, не втрачаючи новин.

**Офіційна документація:** [Body — Updates](https://fastapi.tiangolo.com/uk/tutorial/body-updates/) — `PATCH` і `exclude_unset`; [Response Status Code](https://fastapi.tiangolo.com/uk/tutorial/response-status-code/) — який код повернути; [Handling Errors](https://fastapi.tiangolo.com/uk/tutorial/handling-errors/) — `HTTPException` і власні обробники.
