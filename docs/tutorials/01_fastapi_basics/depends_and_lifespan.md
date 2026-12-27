---
title: "FastAPI: спільне сховище через Depends і lifespan"
description: "Як у FastAPI створити ресурс один раз і віддати всім ендпоінтам: залежність з yield і scope=lifespan, підміна в тестах, чому не глобальна змінна."
---

# FastAPI: спільне сховище через Depends і lifespan

**Коротко.** Ресурс, потрібний усім запитам, створи в залежності з `yield` і `scope="lifespan"`: код до `yield` виконається під час старту сервера, після – під час зупинки. Ендпоінт просить його через `Depends`, а тест підмінює одним рядком через `dependency_overrides`. З глобальною змінною так не вийде.

> Крок 1 · розділ 2 з 7. Код: [`news_hub/store.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/store.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/01_fastapi_basics/news_hub/api.py).
> Теорія: [Залежності: `Depends` і `lifespan`](../../03_fastapi_core/dependencies.md).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, чому ендпоінт не повинен сам створювати сховище чи клієнта бази. Ти побачиш, як одна функція з `yield` створює сховище при старті сервера і прибирає при зупинці, а `Depends` роздає його ендпоінтам. І ти підміниш залежність у тесті одним рядком.

## Задача { #task }

У попередньому розділі `list_news` отримав `store: StoreDep` і просто ним користувався. Звідки взялося сховище? Щоб відповісти, спершу подивимось, як це було в прототипі.

У прототипі кожен ендпоінт сам діставав базу: `db = get_db()` → `db.news.find(query)`. Такий ендпоінт знає про MongoDB, і протестувати його без MongoDB неможливо.

??? question "Подумай: ти хочеш перевірити тестом, що `GET /api/news?lang=uk` фільтрує правильно. Що тобі знадобиться, якщо ендпоінт усередині сам викликає `get_db()`?"
    Справжня MongoDB: запущена, з тестовими даними, і бажано окрема від робочої. Ендпоінт не дає жодного способу сказати «візьми інше сховище». Він сам вирішує, звідки брати дані.

    Тест, якому для перевірки фільтра потрібна запущена база, — повільний і крихкий. А в кроці 3 ми хочемо замінити сховище на SQLAlchemy. Тоді довелося б переписувати кожен ендпоінт, бо кожен знає про MongoDB.

Отже, задача: ендпоінт має **не знати**, де лежать новини, а лише користуватися ними. Тоді в тестах можна підставити інше сховище, а в кроці 3 — базу, не чіпаючи ендпоінтів.

## Ідея: комора і видача { #idea }

Згадай ресторан з [вступу кроку](index.md#idea). Кухар не бігає в магазин на кожне замовлення. Зранку завгосп **відчиняє комору** і розкладає продукти. Увечері — **зачиняє** і прибирає. А протягом дня кухар каже: «мені борошна», і завгосп **видає**.

Тут три окремі ролі:

- **що є в коморі** — перелік продуктів, якими можна користуватися. У нас це клас `NewsStore` з його методами;
- **хто відчиняє і зачиняє комору** — один раз на весь робочий день. У нас це функція `get_store` з `yield`: код до `yield` FastAPI виконує при старті сервера, після `yield` — при зупинці;
- **хто видає на запит** — щоразу, коли кухар просить. У нас це `Depends`: перед викликом ендпоінта FastAPI дістає йому сховище.

Найважливіше: кухар **не знає**, звідки продукти в коморі. Сьогодні з ринку, завтра з іншого постачальника — він однаково просить «борошна». Так само ендпоінт однаково просить «сховище», хоч це словник у пам'яті, хоч база.

## Зміна 1: клас з контрактом { #store }

**Контракт** — це перелік того, що вміє об'єкт: його методи з параметрами й результатами. Хто користується об'єктом, покладається лише на контракт, а не на те, як він влаштований усередині.

«Де лежать новини» виносимо в клас. Його методи — це все, що ендпоінтам треба від сховища:

```python title="news_hub/store.py"
LANG_IN_URL = {"uk": "/ukr/", "ru": "/rus/"}


def guess_lang(item: dict) -> str:
    """Мова — за шматком рядка в URL."""
    return next((lang for lang, part in LANG_IN_URL.items() if part in item["url"]), "")


def guess_source(item: dict) -> str:
    """Домен — третій шматок після split("/"): https: / '' / www.rbc.ua."""
    return item["url"].split("/")[2].removeprefix("www.")


class NewsStore:
    def __init__(self) -> None:
        self._items: dict[str, dict] = {}         # url → новина: той самий url двічі не збережеться

    def add_many(self, items: Iterable[dict]) -> int:
        """Додає лише нові; повертає, скільки додано."""
        saved = 0
        for item in items:
            if item["url"] not in self._items:
                self._items[item["url"]] = item
                saved += 1
        return saved

    def find(self, *, skip: int = 0, limit: int = 50, category: str = "", source: str = "",
             lang: str = "") -> list[dict]:
        found = [item for item in self._items.values()
                 if (not category or item["category"] == category)
                 and (not source or guess_source(item) == source)
                 and (not lang or guess_lang(item) == lang)]
        return found[skip:skip + limit]

    def count(self) -> int: ...
    def stats(self) -> dict[str, dict[str, int]]: ...
    def clear(self) -> int: ...
```

Прочитаймо по частинах:

- `self._items` — словник, де ключ — `url` новини, значення — сама новина (теж словник, як її дав парсер). Підкреслення на початку імені означає «внутрішнє, ззовні не чіпай».
- `add_many` додає новину, лише якщо такого `url` ще немає, і рахує, скільки справді додала. У Mongo те саме робили `$setOnInsert` + `upsert`.
- `find` фільтрує: умова `not category or item["category"] == category` означає «якщо категорію не задано — пропускай усе, інакше — лише збіг». Наприкінці зріз `[skip:skip + limit]` — це і є пагінація.
- Мови й джерела в словнику від парсера немає. Тому `guess_lang` і `guess_source` **вгадують** їх з рядка URL. Це працює на знімку, але це латка: де вона ламається — у розділі [Чому не dict: 5 проблем](pains.md).
- `count`, `stats`, `clear` — скільки новин, статистика за категорією, мовою й джерелом, очищення (повертає, скільки видалено).

??? question "Подумай: ти двічі поспіль зібрав ті самі 168 новин зі знімка. Скільки новин буде в сховищі і що поверне другий `add_many`?"
    У сховищі 168, а другий `add_many` поверне `0`. Ключ словника — `url`. Тому повторний збір тих самих новин нічого не дублює: `add_many` повертає, скільки **справді нових**. Запуск через API — у [розділі 4](scrape_endpoint.md#result): `вдруге: {'news_found': 168, 'news_saved': 0, 'news_total': 168}`.

Порівняй, як змінився ендпоінт `GET /api/news`:

```diff title="GET /api/news: прототип → крок 1"
 @app.get("/api/news")
-async def list_news(skip: int = Query(default=0, ge=0), limit: int = ..., category: str = ..., ...):
-    db = get_db()
-    query: dict = {}
-    if category:
-        query["category"] = category
-    ...
-    cursor = db.news.find(query).sort("scraped_at", -1).skip(skip).limit(limit)
-    docs = await cursor.to_list(length=limit)
-    return [_doc_to_item(d) for d in docs]
+async def list_news(store: StoreDep, skip: Annotated[int, Query(ge=0)] = 0, limit: ..., ...) -> list[dict]:
+    return store.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
```

Було: ендпоінт сам діставав базу, складав запит MongoDB і перетворював документи на новини. Стало: один рядок «попроси сховище знайти». Усе знання про зберігання переїхало в `NewsStore`.

## Зміна 2: одна функція створює, `Depends` віддає { #depends }

Лишилось два питання: **хто** створює `NewsStore` і **як** ендпоінт його отримує. Відповідь — у п'яти рядках коду:

```python title="news_hub/api.py (фрагмент)"
def get_store() -> Iterator[NewsStore]:
    store = NewsStore()                  # при старті застосунку, до першого запиту
    yield store                          # тут сервер працює
    store.clear()                        # при зупинці


StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]
```

Розберемо від простого до складного.

**Крок 1: функція з `yield`.** `get_store` не `return`-ить сховище, а `yield`-ить його. Такі функції ти бачив у Python — це генератори: вони зупиняються на `yield` і продовжуються пізніше. FastAPI користується цим так:

- усе **до** `yield` — підготовка: створити сховище;
- сам `yield store` — «ось сховище, користуйтеся»; тут функція чекає, хоч годину, хоч місяць;
- усе **після** `yield` — прибирання: очистити сховище.

Відкрив і закрив — поруч, в одній функції. Не треба шукати по файлу, де ресурс створюється, а де закривається.

**Крок 2: `Depends(get_store)`.** Це інструкція для FastAPI: «перед викликом ендпоінта виклич `get_store` і передай результат у параметр». Ендпоінт `list_news(store: StoreDep, ...)` нічого не створює сам.

??? question "Подумай: `get_store` ніде в нашому коді не викликається. Хто її викликає і коли?"
    FastAPI. Перед викликом `list_news` він читає її підпис, бачить `store: StoreDep`, а в `StoreDep` — `Depends(get_store, ...)`. Тоді він сам викликає `get_store` і передає те, що вона віддала через `yield`, у параметр `store`.

    Ендпоінт оголошує, **що** йому потрібно, а не **звідки** це взяти. Звідки — знає `get_store`.

**Крок 3: `scope="lifespan"` — коли саме.** Без цього параметра FastAPI викликав би `get_store` на **кожен запит**: кожен запит отримав би нове порожнє сховище, і новини, зібрані одним запитом, наступний уже не побачив би. `scope="lifespan"` каже: «виклич один раз на **весь час життя застосунку** (англ. *lifespan*)». Код до `yield` виконується при старті сервера, після `yield` — при зупинці, а всі запити між ними отримують **той самий** об'єкт.

??? question "Подумай: сервер стартував, прийшло два запити, сервер зупинили. Скільки разів створиться `NewsStore` і коли?"
    Один раз, і ще **до** першого запиту. Перевіримо: додамо `print` у створення й очищення сховища і запустимо застосунок через `TestClient` (він запускає застосунок так само, як сервер, тільки без мережі):

    ```python
    print("до with")
    with TestClient(app) as c:
        print("сервер працює, запитів ще не було")
        c.get("/api/news/count"); c.get("/api/news/count")
        print("два запити")
    print("після with")
    ```

    ```text
    до with
    старт: NewsStore()
    сервер працює, запитів ще не було
    два запити
    зупинка: store.clear()
    після with
    ```

    `NewsStore()` створився при старті, ще до запитів. Обидва запити отримали той самий об'єкт. `clear()` спрацював один раз — при зупинці.

**Крок 4: `Annotated` і псевдонім `StoreDep`.** `Annotated[NewsStore, Depends(...)]` тримає дві речі в одному записі: тип для людини й mypy і інструкцію для FastAPI. `StoreDep` — коротке ім'я, щоб не повторювати цей запис у кожному ендпоінті.

Повна теорія цих записів:

| Запис | Що означає |
|---|---|
| функція з `yield` | залежність з підготовкою і прибиранням: до `yield` — створити ресурс, `yield` — віддати, після `yield` — закрити |
| `Depends(get_store)` | «перед викликом ендпоінта виклич `get_store` і передай результат». Ендпоінт оголошує, *що* йому потрібно, а не *звідки* це взяти |
| `scope="lifespan"` | залежність живе весь час роботи застосунку: створюється один раз при старті, закривається при зупинці. Без нього — на кожен запит |
| `Annotated[NewsStore, Depends(...)]` | тип для mypy і `/docs` плюс інструкція для FastAPI в одному записі |
| `StoreDep` | псевдонім, щоб не повторювати `Annotated[...]` у кожному ендпоінті |

??? question "Подумай: навіщо `Annotated[NewsStore, Depends(...)]`, а не просто `store = Depends(get_store)`?"
    `Annotated` тримає дві речі в одному записі. Перша — тип `NewsStore`: mypy знає, що в `store` є метод `find`, і підкаже одруківку. Друга — інструкція `Depends(get_store, ...)` для FastAPI: Python її ігнорує, а FastAPI читає. А псевдонім `StoreDep` дає змогу написати цей запис один раз і вживати в усіх п'яти ендпоінтах, яким потрібне сховище. Саме так радить документація FastAPI.

### Як це робили раніше: `on_event` і функція `lifespan` { #lifespan-function }

Ресурси «на весь час роботи» FastAPI вміє готувати трьома способами. Ти зустрінеш усі три в чужому коді, тому коротко про кожен — від найстарішого.

**1. `@app.on_event("startup")`** — дві окремі функції, на старт і на зупинку.

??? question "Подумай: що скаже FastAPI 0.166, якщо скористатися `@app.on_event('startup')`?"
    Він працює, але видає попередження. Справжній текст:

    ```text
    on_event is deprecated, use lifespan dependencies instead.
    ```

    `on_event` розділяв старт і зупинку на дві окремі функції, і їх легко було розвести по різних кутках файлу. FastAPI прямо радить замінити його на «lifespan dependencies» — саме те, що ми щойно написали.

**2. Функція `lifespan`, передана в `FastAPI(lifespan=...)`** — одна функція з `yield` на весь застосунок, а ресурс кладуть у `app.state` («кишеню» застосунку):

```python
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    app.state.store = NewsStore()        # до першого запиту
    yield                                # тут сервер працює
    app.state.store.clear()              # після зупинки


def get_store(request: Request) -> NewsStore:
    return request.app.state.store       # дістати назад для ендпоінта
```

Це працює, і так написано багато проєктів. Але тут два кроки там, де вистачає одного: спершу покласти ресурс у `app.state`, потім окрема функція дістає його назад. І mypy не знає, що лежить в `app.state` — там може бути будь-що.

**3. Lifespan-залежність `Depends(..., scope="lifespan")`** — наш спосіб, з'явився у FastAPI 0.166. Ресурс створюється, віддається і закривається в одній функції, без `app.state`.

??? question "Подумай: навіщо тоді взагалі знати про функцію `lifespan` і `app.state`, якщо є lifespan-залежності?"
    Тому що lifespan-залежність бачать лише ті, кого викликає `Depends`: ендпоінти та інші залежності. А в кроці 4 з'явиться **middleware** — код, що обгортає кожен запит ще до вибору ендпоінта, і фонові завдання, що працюють без жодного запиту. `Depends` до них не дістає. Тому ресурси, потрібні і їм (клієнт Redis, клієнт LLM), News Hub створює у функції `lifespan` і кладе в `app.state`. Там же з кроку 3 закривається пул з'єднань з базою.

    Правило вибору: ресурс потрібен **лише ендпоінтам** → lifespan-залежність. Потрібен **ще й middleware чи фоновим задачам** → функція `lifespan` + `app.state`. Повне порівняння — [Lifespan-залежності](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps).

Шлях одного запиту `GET /api/news?lang=uk`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["старт сервера: get_store до yield"]
        direction LR
        L1["NewsStore()"] --> L2["yield store<br>один раз"]
    end
    subgraph S1 ["запит: FastAPI читає підпис list_news"]
        direction LR
        Q1["store: StoreDep"] --> Q2["scope=lifespan"] --> Q3["те саме сховище<br>без нового виклику"]
    end
    subgraph S2 ["параметри рядка запиту"]
        direction LR
        P1["lang=uk<br>Literal ok"] ~~~ P2["skip=0, limit=50<br>значення за замовчуванням"]
    end
    subgraph S3 ["виклик ендпоінта"]
        direction LR
        E1["list_news(store, skip, limit, …)"] --> E2["store.find(lang='uk')"] --> E3["list[dict] → JSON"]
    end
    S0 --> S1 --> S2 --> S3

    class L1,Q1,Q2,P2,E1,E2 step
    class L2,Q3 decision
    class P1 warning
    class E3 success
```

Зверни увагу: блок `S0` виконується **один раз** при старті, а блоки `S1`–`S3` — на **кожен** запит. Сховище одне на всі запити, тому новини, зібрані одним запитом, бачить наступний.

## Результат: підміна в тестах { #tests }

Тепер виграш, заради якого все це робилось. Живий скрапінг ходить у мережу, а тестам мережа не потрібна: вона повільна, і rbc.ua може бути недоступний. `app.dependency_overrides` підміняє залежність на час тесту:

```python title="tests/test_api.py (фрагмент)"
async def fake_scraper(pages: list[str] | None) -> ScrapeOutcome:
    page = PageResult(url=(pages or ["https://www.rbc.ua/ukr/news/"])[0], start=0.0, end=0.1, count=2)
    return ScrapeOutcome(pages=[page], news=FAKE_NEWS, total_time=0.1)


@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:          # with → спрацює lifespan: нове порожнє сховище
        yield c
    app.dependency_overrides.clear()
```

- Ключ `dependency_overrides` — сама функція-залежність (`get_scrapers`), значення — чим її замінити.
- `fake_scraper` — підробка: має той самий підпис, що й справжній скрапер, але одразу повертає дві заготовлені новини `FAKE_NEWS`.
- `TestClient` надсилає запити прямо в застосунок, без uvicorn і мережі.
- `app.dependency_overrides.clear()` після тесту повертає справжні залежності, щоб підміна не «протекла» в інші тести.

Те саме працює і для сховища. Підміняємо `get_store` на сховище з трьома новинами:

```python
fake = NewsStore()
fake.add_many(load_snapshot()[:3])
app.dependency_overrides[get_store] = lambda: fake
with TestClient(app) as c:
    print("override:", c.get("/api/news/count").json())
app.dependency_overrides.clear()
```

```text
override: {'count': 3}
```

Ендпоінт `news_count` не змінився ані на символ, а відповідає з іншого сховища.

??? question "Подумай: що станеться, якщо створити `TestClient(app)` без `with` і одразу надіслати запит?"
    `with TestClient(app)` — це «старт сервера»: лише тоді FastAPI запускає lifespan-залежності. Без `with` сховища ще ніхто не створив:

    ```python
    c = TestClient(app)          # без with
    c.get("/api/news/count")
    ```

    ```text
    DependencyScopeError: Lifespan dependency <function get_store at 0x7ce8cf4d1d00> was not initialized. Register it before startup and run the application's lifespan. In tests, use TestClient as a context manager.
    ```

    Комору ніхто не відчинив: код до `yield` не виконався. FastAPI сам підказує рішення в останньому реченні: «у тестах користуйся `TestClient` як контекстним менеджером», тобто через `with`.

!!! warning "Підміна lifespan-залежності — до `with`"
    Lifespan-залежність FastAPI створює **при старті**. Тому `app.dependency_overrides[get_store] = ...` треба записати **до** `with TestClient(app)`, як у прикладі вище. Підміна всередині `with` запрацює лише з наступного старту.

    ```python
    with TestClient(app) as c:
        app.dependency_overrides[get_store] = lambda: fake      # запізно: сховище вже створене
        print("підміна всередині with:", c.get("/api/news/count").json())
    with TestClient(app) as c:
        print("наступний старт:", c.get("/api/news/count").json())
    ```

    ```text
    підміна всередині with: {'count': 0}
    наступний старт: {'count': 3}
    ```

??? question "Подумай: перший тест зібрав 168 новин. Другий тест відкриває новий `with TestClient(app)`. Скільки новин він побачить?"
    Нуль. Кожен `with` — це новий «старт сервера», тобто новий виклик `get_store` і нове порожнє `NewsStore()`. Запуск:

    ```text
    перший: 168
    другий: {'count': 0}
    ```

    Тести не бачать даних одне одного. Це саме те, що потрібно: результат тесту не залежить від того, які тести йшли перед ним.

Тестування API повністю — [крок 5](../05_api_testing/index.md).

## Чому не глобальна змінна { #why-not-global }

Здавалося б, простіше написати `store = NewsStore()` на рівні модуля й користуватися ним напряму. Навіщо функція з `yield`, `scope="lifespan"` і `Depends`?

??? question "Подумай: два тести поспіль з глобальним `store = NewsStore()`. Перший збирає знімок, другий чекає порожнє сховище. Що побачить другий?"
    168 новин. Ось маленький застосунок з глобальною змінною (його нема в репозиторії, ми написали його лише для цього досліду):

    ```python
    store = NewsStore()                      # глобальна змінна: створюється при імпорті
    app = FastAPI()


    @app.post("/api/scrape")
    async def scrape() -> dict[str, int]:
        return {"news_saved": store.add_many(load_snapshot())}


    @app.get("/api/news/count")
    async def news_count() -> dict[str, int]:
        return {"count": store.count()}


    with TestClient(app) as client:          # «тест 1» збирає знімок
        print("тест 1:", client.post("/api/scrape").json())
    with TestClient(app) as client:          # «тест 2» чекає порожнє сховище
        print("тест 2:", client.get("/api/news/count").json())
    ```

    ```text
    тест 1: {'news_saved': 168}
    тест 2: {'count': 168}
    ```

    Глобальна змінна створюється один раз, при імпорті модуля, і живе, поки живе процес. `with TestClient` її не скидає. Другий тест бачить новини першого. Якщо поміняти тести місцями, результат зміниться — найгірший вид тестів.

Повне порівняння:

| Глобальна змінна | lifespan-залежність `Depends(get_store, scope="lifespan")` |
|---|---|
| ендпоінт жорстко зв'язаний з `NewsStore` | ендпоінт знає лише тип; реалізацію підставляє FastAPI |
| сховище живе між тестами: один тест бачить новини іншого | кожен `with TestClient(app)` — нове порожнє сховище |
| підмінити можна лише `monkeypatch` | `dependency_overrides[get_store] = ...` |
| створюється при імпорті, навіть якщо сервер не стартує | створюється при старті, закривається при зупинці |

У кроці 3 `get_store` поступиться сесії бази, а ендпоінти лишаться тими самими: вони й далі отримують «щось із методами `find`, `add_many`, `count`…».

## Правило { #rule }

!!! tip "Правило"
    Ресурс, який живе довше за запит (сховище, пул з'єднань, HTTP-клієнт), створюй у залежності з `yield` і `scope="lifespan"`: до `yield` — створити, після — закрити. Ендпоінт просить ресурс через `Depends`, а не створює його. Тоді тест підмінює ресурс одним рядком. Якщо ресурс потрібен ще й middleware чи фоновим задачам — функція `lifespan` + `app.state` ([вище](#lifespan-function)).

## Підсумок { #summary }

1. **Контракт сховища — це його методи.** Ендпоінти покладаються лише на них, тому реалізацію можна замінити.
2. **Залежність з `yield` і `scope="lifespan"` — код при старті (до `yield`) і зупинці (після `yield`) сервера.** Ресурс створюється один раз, усі запити отримують той самий.
3. **`Depends` — «перед викликом ендпоінта дістань мені це».** Ендпоінт каже, що йому треба, FastAPI вирішує звідки.
4. **`dependency_overrides` підміняє залежність у тесті одним рядком**, а `with TestClient(app)` дає кожному тесту нове сховище.
5. **Глобальна змінна живе між тестами** і жорстко зв'язує ендпоінт з однією реалізацією.

## Перевір себе { #check }

1. Ти додав у `get_store` рядок `print("старт")` до `yield`. Скільки разів він надрукується, якщо до сервера прийде 100 запитів? А якщо прибрати `scope="lifespan"`?
2. Тест падає з `DependencyScopeError: Lifespan dependency ... was not initialized`. Що перевіриш першим?
3. Як у тесті підмінити скрапер, щоб він не ходив у мережу? Що треба зробити після тесту?
4. Чому ендпоінти не зміняться, коли в кроці 3 сховище стане базою?

??? success "Відповіді"

    1. Один раз: з `scope="lifespan"` код до `yield` виконується при старті, а не на кожен запит. Без `scope="lifespan"` — 100 разів, і кожен запит отримає нове порожнє сховище.
    2. Чи створено `TestClient` у `with`. Без `with` застосунок не стартує і lifespan-залежності не створюються.
    3. `app.dependency_overrides[get_scrapers] = lambda: {...}` з підробкою; після тесту — `app.dependency_overrides.clear()`.
    4. Вони отримують сховище через `Depends` і користуються лише його методами (`find`, `add_many`, `count`…). Зміниться `get_store` і клас сховища, а не ендпоінти.

**Далі:** [Парсер новин на Python: приклад з BeautifulSoup](parser.md). Сховище є, але звідки в ньому беруться новини? Спершу розберемо `parse_rbc_news`, який дістає їх зі сторінки rbc.ua, а потім дамо Тарасові кнопку «оновити».

**Офіційна документація:** [Dependencies](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends` і псевдоніми `Annotated`; [Dependencies with yield](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/) — відкрити й закрити ресурс, `scope`; [Lifespan Events](https://fastapi.tiangolo.com/advanced/events/) — старт і зупинка застосунку; [Advanced Dependencies](https://fastapi.tiangolo.com/uk/advanced/advanced-dependencies/) — `scope`, `max_concurrency`.
