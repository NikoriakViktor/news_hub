---
title: "FastAPI завдання для практики: свій ендпоінт і помилки"
description: "Практика FastAPI після першого кроку: перевірка проєкту тестами, типові помилки, розібраний приклад, власний ендпоінт і пошук помилки в чужому коді."
---

# FastAPI завдання для практики: свій ендпоінт і помилки

**Коротко.** Щоб закріпити FastAPI, спершу запусти тести проєкту, потім зміни готовий приклад, напиши власний ендпоінт і знайди помилку в чужому коді. Завдання йдуть від розібраного до самостійного. Наприкінці є таблиця понять кроку і питання для самоперевірки.

> **Що ти винесеш з цього розділу.** Ти перевіриш, що крок працює, і закриєш історію кроку: чи отримав Тарас свої новини. Потім — практика за зростанням самостійності: розібраний приклад, зміна прикладу, власний ендпоінт і пошук помилки в чужому коді.

## Перевір, що крок робочий { #check }

З папки `steps/01_fastapi_basics`:

```text
$ pytest -q -p no:cacheprovider
...............                                                          [100%]
15 passed in 1.06s
```

Тести API: порожнє сховище, збір зі знімка й фільтри, повторний збір, випадки `422`, чужий сайт, очищення, перелік шляхів в OpenAPI. І три тести `test_pain_*`. Вони теж зелені — і це погана новина: вони фіксують, що сервер віддає сміття, `/docs` не знає полів новини, а мова вгадується за шматком рядка. Розбір — у розділі [Чому не dict: 5 проблем](pains.md). Крок 2 перевертає ці тести.

??? question "Подумай: тести API надсилають запити до сервера, і серед них є живий збір. Чому вони проходять за частку секунди й без мережі?"
    Бо `TestClient` надсилає запити прямо в застосунок, без uvicorn і мережі. А живий скрапер тести підміняють через `app.dependency_overrides[get_scrapers]` на підробку, яка одразу повертає дві заготовлені новини ([розділ 2](depends_and_lifespan.md#tests)). Кожен тест відкриває `with TestClient(app)`, тож отримує нове порожнє сховище.

## Розгадка історії кроку { #story-solved }

На початку кроку Тарас питав: «Куди мені звертатися?» І ми поставили сервісові три вимоги ([вступ кроку](index.md#problem)). Перевір, чим закрито кожну:

| Вимога | Чим закрито | Де перевірили |
|---|---|---|
| перевіряти все, що приходить ззовні | типи параметрів, `Query(...)`, `Literal`, тіло `ScrapeRequest`, ручна перевірка домену; порушення → `422` | [розділ 1](fastapi_app.md#errors), [розділ 4](scrape_endpoint.md#result) |
| описувати себе | `/openapi.json`, `/docs`, `/redoc` з коду; колекція Postman | [розділ 5](openapi_and_postman.md#openapi) |
| не зупинятися під час збору | `async def` + `aiohttp`, сторінки одночасно через `gather` | [розділ 6](async_measurements.md#results), [розділ 4](scrape_endpoint.md#live) |

Тепер в Тараса є адреса `GET /api/news`, кнопка «оновити» `POST /api/scrape` і меню `/docs`, яке не застаріє.

Але одну річ сервіс не перевіряє зовсім — **дані, які він віддає**. Те, що прийшло з чужого сайту, іде до Тараса як є. Це не вимога, яку ми забули, а межа того, що вміє FastAPI сам по собі: [Чому не dict: 5 проблем](pains.md).

## Чекліст { #checklist }

- [ ] `fastapi dev` запускається, `/health` відповідає `{"status": "ok"}`.
- [ ] `POST /api/scrape` з `{"source": "snapshot"}` → `news_saved: 168`; удруге → `news_saved: 0`.
- [ ] `GET /api/news?lang=uk&limit=2` повертає дві новини; `?limit=0` → `422` з `loc: ["query", "limit"]`.
- [ ] У `/docs` три групи: `news`, `scrape`, `system`.
- [ ] Колекція Postman проходить: 7 запитів, 12 перевірок.
- [ ] Можеш показати в `/docs`, чому Тарас не дізнається з опису, які поля в новини.
- [ ] Можеш пояснити, чому `/sync-broken` на 10 запитах триває ~20 с, а `/sync-safe` — ~2 с.

## Типові помилки { #mistakes }

Кожна помилка нижче — маленька детективна справа: симптом, причина, що зробити. Спершу спробуй здогадатися про причину сам.

??? question "Подумай: ти запускаєш `fastapi dev` у корені репозиторію і бачиш `Could not find a default file to run`. Код на місці. У чому справа?"
    `fastapi dev` шукає застосунок відносно **поточної папки**. У папці кроку лежить `pyproject.toml` з рядком `entrypoint = "news_hub.api:app"`, і команда бере адресу звідти. У корені репозиторію такого файлу немає, як і `main.py`, тож шукати нічого. Вивід (FastAPI 0.168):

    ```text
     ⚡️ Starting FastAPI in development mode

        Could not find a default file to run, please provide an explicit path
    ```

    Те саме зі старим способом запуску: `uvicorn news_hub.api:app` не з папки кроку закінчується `ModuleNotFoundError: No module named 'news_hub'`.

    Старіші версії uvicorn писали те саме інакше: `Error loading ASGI app. Could not import module "news_hub.api"`. Рішення одне: `cd steps/01_fastapi_basics`.

??? question "Подумай: сервер не стартує з `address already in use`, хоча ти «нічого не запускав». Що сталося?"
    На порту вже слухає інший процес: часто — твій же uvicorn, запущений раніше в іншому терміналі. Вивід:

    ```text
    ERROR:    [Errno 98] error while attempting to bind on address ('127.0.0.1', 8000): address already in use
    ```

    Зупини старий процес або запусти на іншому порту: `uvicorn ... --port 8010`.

Усі типові помилки разом:

| Симптом | Причина | Що зробити |
|---|---|---|
| `Could not find a default file to run` (з `uvicorn` — `ModuleNotFoundError: No module named 'news_hub'`) | `fastapi dev` запущено не з папки кроку: немає `pyproject.toml` з `entrypoint` | `cd steps/01_fastapi_basics`, потім `fastapi dev` |
| `DependencyScopeError: Lifespan dependency ... was not initialized` у тесті | `TestClient(app)` без `with` — застосунок не стартував, lifespan-залежність не створена | `with TestClient(app) as client:` |
| `422` на запит, який «точно правильний» | параметр передано не туди: модель — у тілі JSON, простий тип — у рядку запиту | дивись `loc`: `["query", …]` чи `["body", …]` |
| `422` з `loc: ["body"]` і `Field required` на `POST /api/scrape` | тіло не надіслано зовсім | надішли хоча б `{}` |
| `POST /api/scrape` повертає сторінки з `error: ClientResponseError: 403` | сайт не пускає запити з твоєї мережі | працюй зі знімком: `{"source": "snapshot"}` |
| `[Errno 98] address already in use` (Windows: `[WinError 10048]`) | порт 8000 зайнятий іншим процесом | `uvicorn ... --port 8010` |

## Практика { #practice }

### Розібраний приклад: `GET /api/news/sources` { #worked-example }

Задача: список джерел з кількістю новин — `{"rbc.ua": 167, "auto.rbc.ua": 1}`.

Розв'яжемо її в три кроки. Ці три питання варто ставити собі перед кожним новим ендпоінтом.

1. **Шлях і метод.** Читаємо, отже `GET`; ресурс — джерела новин → `/api/news/sources`.
2. **Звідки дані.** `store.stats()["source"]` уже рахує джерела, нової логіки не треба.
3. **Що повертаємо.** `dict[str, int]`: анотація результату одразу стає схемою в `/docs`.

??? question "Подумай: чи потрібна новому ендпоінту власна логіка підрахунку, чи щось уже є в `NewsStore`?"
    Уже є. `NewsStore.stats()` повертає словники `category`, `lang` і `source` з кількістю новин. Нам потрібен лише третій. Ендпоінт — тонкий шар над сховищем: він перекладає HTTP-запит у виклик методу.

```python
from fastapi.testclient import TestClient
from news_hub.api import StoreDep, app


@app.get("/api/news/sources", tags=["news"])
async def news_sources(store: StoreDep) -> dict[str, int]:
    """Джерела новин і скільки новин з кожного."""
    return store.stats()["source"]


with TestClient(app) as client:
    client.post("/api/scrape", json={"source": "snapshot"})
    print(client.get("/api/news/sources").json())
    print("/api/news/sources" in client.get("/openapi.json").json()["paths"])
```

??? question "Подумай: що надрукує другий `print`? Ми ж не писали жодної документації для нового ендпоінта."
    ```text
    {'rbc.ua': 167, 'auto.rbc.ua': 1}
    True
    ```

    Новий маршрут одразу з'явився в описі OpenAPI, а отже, і в `/docs`. Документацію не писали — FastAPI склав її з коду.

Порядок маршрутів має значення. Якби в застосунку був маршрут `/api/news/{news_id}`, оголошений **раніше**, запит `/api/news/sources` потрапив би в нього з `news_id="sources"`. Конкретні шляхи оголошуй перед шляхами з параметрами — [докладніше](../../03_fastapi_core/path_and_query.md#route-order).

### Зміни приклад { #modify }

1. Додай до `/api/news/sources` параметр `min_count: Annotated[int, Query(ge=1)] = 1` — повертати лише джерела, де новин не менше `min_count`. Перевір `422` для `min_count=0`.
2. Додай у колекцію Postman запит «8. джерела» з перевіркою, що сума значень дорівнює `total` зі збору.

### Спробуй самостійно: пошук за словом { #search }

Ендпоінт `GET /api/news/search?q=…`:

- `q` — обов'язковий, 2–60 символів (`q: Annotated[str, Query(min_length=2, max_length=60)]`, без `=`);
- шукає `q` у заголовку без урахування регістру (`q.lower() in item["title"].lower()`), повертає `list[dict]`;
- пошук — метод `NewsStore.search(q, limit)`, а не код в ендпоінті.

**Критерії перевірки:** `?q=Зеленськ` на знімку повертає лише новини з цим словом у заголовку (у знімку їх 11); `?q=а` → `422`; тест у `tests/test_api.py`.

??? question "Подумай: чому пошук має бути методом `NewsStore.search`, а не кодом в ендпоінті?"
    З тієї ж причини, що й `find`: у кроці 3 сховище стане базою, і пошук там робитиметься SQL-запитом. Якщо логіка пошуку живе в сховищі, ендпоінт не зміниться. Якщо в ендпоінті — його доведеться переписувати.

У прототипі `/api/news/trends` робив пошук через `$regex` з рядка користувача. Чому так не варто — [крок 8](../08_security/index.md).

### Знайди помилку { #find-bug }

Новачок додав ендпоінт «зібрати одну сторінку» через `requests`:

```python title="news_hub/api.py"
import requests

@app.post("/api/scrape/page")
async def scrape_page(url: str, store: StoreDep) -> dict[str, int]:
    html = requests.get(url, timeout=15).text
    return {"saved": store.add_many(parse_rbc_news(html))}
```

Локально з одним користувачем усе працює. Що станеться, коли rbc.ua відповідатиме 10 секунд, а до агрегатора прийде ще кілька запитів? Знайди дві проблеми.

??? success "Відповідь"

    1. **`requests.get` у `async def` блокує цикл подій.** Поки сторінка вантажиться (до 15 с), сервер не відповідає нікому, навіть `/health`. Це `/sync-broken` з [вимірів](async_measurements.md#results): 10 таких запитів — 10 × час сторінки. Виправлення: асинхронний клієнт з `await` (`aiohttp`, як у `scraper.py`, або `httpx.AsyncClient`) або `def` замість `async def`, щоб FastAPI виконав функцію в пулі потоків.
    2. **`url: str` без перевірки — SSRF.** Будь-хто може попросити сервер завантажити `http://localhost:…` чи внутрішню адресу. Виправлення: перевірка домену, як у `scrape`, а краще — тип `HttpUrl` з валідатором ([крок 2](../02_typing_pydantic/newsitem_in_api.md)).

    Бонус: `url: str` без моделі — це параметр **рядка запиту** (`POST /api/scrape/page?url=…`), а не тіла. Для `POST` з даними краще модель у тілі.

## Підсумок { #summary }

| Поняття | Що запам'ятати |
|---|---|
| `FastAPI()` + `@app.get/post/delete` | маршрут = метод + шлях → функція |
| Параметри | простий тип — з рядка запиту; клас від `BaseModel` — з тіла; `Depends` — із залежності |
| `Annotated[int, Query(ge=, le=)] = 50`, `Literal` | правила перевірки параметрів; порушення → `422` |
| `422` | `detail[i].loc` — де помилка, `msg` — що не так |
| `-> list[dict]` | FastAPI віддає словники як є; у `/docs` — «об'єкт з будь-якими полями» |
| `HTTPException(422, ...)` | ручна помилка: `detail` — рядок, без `loc` |
| `Depends`, `Annotated` | ендпоінт просить ресурс, FastAPI дає; у тестах — `dependency_overrides` |
| `Depends(get_store, scope="lifespan")` | залежність на весь час роботи: код до `yield` — при старті, після — при зупинці (замість `on_event`) |
| `/docs`, `/redoc`, `/openapi.json` | опис API, який FastAPI будує сам |
| Postman / newman | збережені запити з перевірками; newman — те саме з консолі й CI |
| `async def` vs `def` | `async def` — у циклі подій, лише з `await`; блокуючий код — у `def` (пул потоків) або через async-бібліотеку |
| Вимір | перевір клієнт і тайм-аути, перш ніж робити висновки про сервер |

## Самоперевірка { #self-check }

1. Звідки FastAPI бере значення параметра `limit: Annotated[int, Query(ge=1)] = 50`, а звідки — `request: ScrapeRequest`?
2. Що поверне `GET /api/news?limit=0` і де у відповіді шукати причину?
3. Навіщо сховище в `Depends`, якщо можна створити глобальну змінну `store = NewsStore()`?
4. Що робить код до і після `yield` у `get_store` і навіщо `scope="lifespan"`?
5. Чим відрізняються `/docs` і колекція Postman? Коли що використовувати?
6. `async def` + `time.sleep(2)`, 20 одночасних запитів — скільки чекатиме останній і чому? А з `def`?
7. Чому `POST /api/scrape` приймає сторінки лише з rbc.ua? Що в цій перевірці ще не так?

??? success "Відповіді"

    1. `limit` — з рядка запиту (`?limit=5`), бо це простий тип; `ScrapeRequest` — клас від `BaseModel`, тому з JSON-тіла.
    2. `422`, `detail[0].loc == ["query", "limit"]`, `msg` — «Input should be greater than or equal to 1».
    3. Залежність можна підмінити в тестах (`dependency_overrides`) і замінити реалізацію (SQLAlchemy в кроці 3), не змінюючи ендпоінтів. Глобальна змінна жорстко зв'язує код з однією реалізацією і живе між тестами.
    4. До `yield` — один раз при старті (створити сховище, пул з'єднань), після — при зупинці (закрити, прибрати).
    5. `/docs` — спробувати запит тут і зараз, прочитати контракт. Postman — зберегти набір запитів із перевірками, поділитися з командою, проганяти в CI через newman.
    6. ~40 с: `time.sleep` займає цикл подій, запити виконуються по черзі (виміряно: 40.03 с). З `def` — ~2 с: FastAPI виконує функції в пулі потоків (виміряно: 2.03 с).
    7. Інакше будь-хто змусить сервер завантажити довільну адресу, зокрема внутрішню (SSRF). А `endswith("rbc.ua")` пропускає і `fakerbc.ua` — це виправить крок 5.

## Що далі { #next }

**Точка росту.** Сервіс працює, але має дві слабкості.

1. **Він вірить парсеру.** Що б не прийшло з сайту, іде до Тараса як є, а `/docs` не знає, які поля в новини. Наступний крок — [Крок 2. Типи і Pydantic](../02_typing_pydantic/index.md): модель `NewsItem` стає межею між чужими даними й нашим кодом, а `/docs` — точним.
2. **Він забуває.** Після перезапуску сховище порожнє. Це закриє [Крок 3. База даних: SQLAlchemy і Alembic](../03_sqlalchemy_alembic/index.md).

**Офіційна документація:** [FastAPI: First Steps](https://fastapi.tiangolo.com/uk/tutorial/first-steps/) — перший застосунок і `/docs`; [Query Parameters](https://fastapi.tiangolo.com/uk/tutorial/query-params/) — параметри після `?`; [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`.
