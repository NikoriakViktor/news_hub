---
title: "FastAPI TestClient: приклад тесту й AsyncClient"
description: "Як протестувати ендпоінт FastAPI: TestClient, підміна бази через dependency_overrides, lifespan у тестах, помилка 500 і AsyncClient з ASGITransport."
---

# FastAPI TestClient: приклад тесту й AsyncClient

**Коротко.** Створи `client = TestClient(app)`, виклич `client.get("/notes")` і перевір `response.status_code` та `response.json()`. Базу чи вхід підміни через `app.dependency_overrides`. Щоб виконався `lifespan`, відкривай клієнт через `with`. Для async-тестів бери `httpx.AsyncClient` з `ASGITransport`.

> **Що ти винесеш з цього розділу.** Спершу ти протестуєш ендпоінти найпростішим способом — викличеш їх як звичайні функції Python. Побачиш, що такий тест не бачить головного: валідації, кодів відповіді, middleware. Потім `TestClient` пропустить запит крізь увесь застосунок без мережі й без сервера, а `app.dependency_overrides` підмінить базу й пошту, не чіпаючи код ендпоінтів. Окремо — lifespan-залежності (`Depends(..., scope="lifespan")`, як сховище в кроці 1): чому їх підміняють лише **до** старту. І пастки: `lifespan`, що не запустився, виняток замість `500`, підміни, що пережили тест, `httpx.AsyncClient` для одночасних запитів.
>
> Код: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing) — [`newsapp/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/api.py), [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py), [`tests/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_api.py), [`tests/test_async_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_async_api.py); без pytest — [`demos/plain_call_endpoint.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_call_endpoint.py), [`demos/first_test_client.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/first_test_client.py), [`demos/lifespan_deps_override.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/lifespan_deps_override.py); пастки — [`demos/test_client_pitfalls.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_client_pitfalls.py). `X-Request-ID`, адреси об'єктів і час залежать від запуску.
>
> **Як читати.** У розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Історія: «у тестах усе зелене» { #story }

Дмитро написав ендпоінти новин і перевірив їх так, як уже вміє перевіряти функції: викликав `create_article(...)`, `get_article(...)` у тестах і порівняв результат. Усе зелене.

Тарас підключає мобільний застосунок і пише три повідомлення поспіль:

1. «Надсилаю заголовок з чотирьох літер — у відповідь 422, а в тебе в тестах про це нічого немає. Це так задумано?»
2. «Шукаю `?q=` з порожнім рядком — 422. А в тебе в тесті порожній пошук повертає всі новини».
3. «Мені потрібен заголовок `X-Request-ID` у кожній відповіді, щоб надсилати тобі в баг-репортах. Він точно завжди є?»

Дмитро відкриває свої тести: жоден із них не бачив ні `422`, ні заголовків.

??? question "Подумай: функції ендпоінтів ті самі, що працюють у застосунку. Чому тести, які викликають їх напряму, не бачать того, про що пише Тарас?"
    Бо валідацію тіла й параметрів, коди відповіді і заголовки робить не функція ендпоінта, а **FastAPI навколо неї**. Коли приходить HTTP-запит, FastAPI знаходить маршрут, розбирає JSON, перевіряє його моделлю Pydantic, перевіряє `Query(min_length=2)`, викликає залежності, і лише потім — функцію. А відповідь проходить крізь middleware, яке дописує `X-Request-ID`. Прямий виклик функції пропускає все це. Подивимось на це вживу.

## Спершу — простий Python { #plain-python }

Ендпоінт у FastAPI — звичайна функція Python. Тож найпростіший тест — викликати її, передавши аргументи самому: сесію бази, модель тіла, параметри.

```python title="demos/plain_call_endpoint.py (фрагмент)"
engine = make_engine("sqlite://")
Base.metadata.create_all(engine)

with Session(engine) as db:
    print("1. health()                       →", health())
    article = create_article(ArticleIn(title="Уряд ухвалив бюджет", source="rbc.ua"), db)
    print("2. create_article(...)            →", type(article).__name__, article.slug)
    print("3. search_articles(db, q='')      →", [a.slug for a in search_articles(db, q="")])
    try:
        get_article("немає-такої", db)
    except Exception as error:
        print("4. get_article('немає-такої', db) →", type(error).__name__, error)
    try:
        create_article({"title": "Коро", "source": "rbc.ua"}, db)
    except Exception as error:
        print("5. create_article(dict, db)       →", type(error).__name__, error)
```

??? question "Подумай: що поверне кожен із п'яти викликів? Зокрема: який статус отримає `get_article` для неіснуючої новини, і що буде із заголовком у 4 літери?"
    ```text
    $ python demos/plain_call_endpoint.py
    1. health()                       → {'status': 'ok'}
    2. create_article(...)            → Article уряд-ухвалив-бюджет
    3. search_articles(db, q='')      → ['уряд-ухвалив-бюджет']
    4. get_article('немає-такої', db) → HTTPException 404: новину не знайдено
    5. create_article(dict, db)       → AttributeError 'dict' object has no attribute 'title'
    ```

    Жодного **статусу** немає. `create_article` повернула об'єкт таблиці `Article`, а не JSON з `201`. `get_article` кинула виняток `HTTPException` — перетворює його на відповідь `404` FastAPI, а не функція. Порожній пошук повернув усе, хоча `Query(min_length=2)` мав би відповісти `422`. А словник із заголовком у 4 літери навіть не дійшов до Pydantic: впав `AttributeError`, якого у справжньому застосунку не буває.

??? question "Подумай: чого цей спосіб тестування не бачить зовсім? Назви щонайменше чотири речі."
    1. **Валідацію.** Перевірку тіла (`ArticleIn`) і параметрів (`Query(min_length=2)`) робить FastAPI перед викликом функції. Прямий виклик її оминає — тест не бачить `422`.
    2. **Коди й тіло відповіді.** `201`, `404`, `409` і серіалізацію через `response_model` (`ArticleOut` без поля `id`) робить FastAPI після функції.
    3. **Middleware.** `X-Request-ID` дописує `request_id`, через яке проходить кожен HTTP-запит. Функцію воно не огортає.
    4. **Залежності.** Сесію `db` ми створили самі. Справжній `get_db` з його `COMMIT`/`ROLLBACK` і `lifespan`, що готує фабрику сесій, у тесті не виконувались.
    5. **Обробку помилок.** Що побачить клієнт, якщо ендпоінт кине несподіваний виняток: `500` без подробиць чи трасування з паролем?

    Інший очевидний шлях — запустити справжній сервер (`fastapi dev`) і слати запити по мережі. Він бачить усе, але повільний, потребує вільного порту, а база й пошта в ньому будуть справжні.

## Проблема { #problem }

Функцію перевіряє виклик функції. Ендпоінт — це вже більше: маршрут, перевірка тіла Pydantic, залежності (`Depends`), middleware, обробники помилок, `lifespan`, серіалізація відповіді. Тест, що викликає функцію ендпоінта напряму, нічого з цього не перевіряє — ми щойно це бачили. Запускати справжній сервер (`uvicorn`) і слати запити по мережі — повільно, потрібен вільний порт, а база й пошта будуть справжні.

Потрібен третій шлях: запит, що проходить **увесь** стек застосунку, як від браузера, але без мережі, за мілісекунди, і з тестовою базою та фейковою поштою замість справжніх.

## Як це вирішує FastAPI { #solution }

FastAPI (точніше, Starlette, на якій він побудований) дає два інструменти:

| Біль | Що дає FastAPI |
|---|---|
| прямий виклик функції пропускає валідацію, статуси, middleware | **`TestClient`** — клієнт, що викликає ASGI-застосунок **як функцію**, без мережі, але через увесь стек |
| справжній сервер повільний і потребує порту | `TestClient` не відкриває жодного порту: запит — це виклик Python у тому самому процесі |
| у тесті потрібна тестова база й фейкова пошта, а код ендпоінтів змінювати не можна | **`app.dependency_overrides`** — словник «справжня залежність → тестова», який FastAPI перевіряє перед кожним викликом залежності |
| тест має бачити запуск і зупинку застосунку (`lifespan`) | `with TestClient(app)` запускає `lifespan` на вході й зупиняє на виході |
| потрібні одночасні запити | **`httpx.AsyncClient`** з `ASGITransport` — те саме, але в циклі подій тесту |

Це той самий принцип, що й у [попередньому розділі](test_doubles.md#mental-model): залежність, що приходить ззовні, можна підмінити. У FastAPI «параметр» — це `Depends`, а «передати підміну аргументом» — це `dependency_overrides`.

## Як працює всередині { #mental-model }

Запит у тесті проходить той самий шлях, що й від браузера, — лише без мережі. Ось `POST /digest`, де пошту підмінено класом, що кидає `RuntimeError`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. клієнт"]
        direction LR
        A1["client.post('/digest',<br>json={subscribers: [...]})"] --> A2["ASGI-виклик app<br>без мережі"]
    end
    subgraph S2 ["2. middleware request_id"]
        direction LR
        B1["X-Request-ID<br>новий uuid4"]
    end
    subgraph S3 ["3. залежності"]
        direction LR
        C1{"get_db у<br>dependency_overrides?"} -- так --> C2["test_get_db<br>тестова сесія"]
        C3{"get_mailer у<br>overrides?"} -- так --> C4["BrokenMailer()"]
    end
    subgraph S4 ["4. ендпоінт"]
        direction LR
        D1["send_digest"] --> D2["RuntimeError<br>не ConnectionError"]
    end
    subgraph S5 ["5. ServerErrorMiddleware"]
        direction LR
        E1{"raise_server_<br>exceptions?"} -- так --> E2["виняток летить<br>у тест"]
        E1 -- ні --> E3["500<br>Internal Server Error"]
    end
    S1 --> S2 --> S3 --> S4 --> S5

    class A1,A2,B1,D1 step
    class C1,C3,E1 decision
    class C2,C4 warning
    class D2,E2 error
    class E3 success
```

Порівняй з простим Python: прямий виклик функції — це лише крок 4. Кроки 1–3 і 5 тест не бачив.

Два клієнти, про які піде мова:

| | `TestClient` | `httpx.AsyncClient` + `ASGITransport` |
|---|---|---|
| тест | звичайна функція | корутина (`@pytest.mark.asyncio`) |
| застосунок | у своєму потоці й циклі подій (anyio portal) | у циклі подій тесту |
| `lifespan` | запускає `with TestClient(app)` | не запускає; `app.router.lifespan_context(app)` |
| виняток застосунку | за замовчуванням летить у тест | летить у тест (`raise_app_exceptions=True`) |
| одночасні запити | ні, по одному | `asyncio.gather` |
| бібліотека | `httpx2` у Starlette 1.x (раніше — `httpx`) | `httpx` |

## Застосунок, який тестуємо { #app }

```python title="newsapp/api.py (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    engine = make_engine(DATABASE_URL)
    Base.metadata.create_all(engine)
    app.state.session_factory = sessionmaker(engine, expire_on_commit=False)
    app.state.mailer = SmtpMailer()
    yield
    engine.dispose()


def get_db(request: Request) -> Iterator[Session]:
    """Сесія на запит: COMMIT, якщо ендпоінт успішний, ROLLBACK — якщо впав."""
    with request.app.state.session_factory() as session:
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


def get_mailer(request: Request) -> Mailer:
    return request.app.state.mailer


DbDep = Annotated[Session, Depends(get_db)]
MailerDep = Annotated[Mailer, Depends(get_mailer)]
```

Ендпоінти: `GET /health`, `POST /articles` (`201`, `409` для дубля, `422` для заголовка без слів), `GET /articles/{slug}` (`404`), `GET /articles?q=` (пошук), `POST /digest` (розсилка через `get_mailer`). Middleware `request_id` повертає `X-Request-ID` клієнта, якщо він безпечний (`[A-Za-z0-9-]{1,64}`), або новий.

Тут ресурси створює функція `lifespan` і кладе їх у `app.state`, а залежності `get_db` і `get_mailer` їх звідти беруть. Це класичний спосіб. Сховище з [кроку 1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) зроблене інакше — lifespan-залежністю `Depends(get_store, scope="lifespan")`. Тестуються обидва способи через `dependency_overrides`, але з різницею в часі підміни — про неї [окремий розділ](#lifespan-deps).

## `TestClient` { #test-client }

`TestClient` — об'єкт з методами `get`, `post`, `delete`…, як у HTTP-клієнта. Лише запит іде не в мережу, а прямо в `app`:

```python title="demos/first_test_client.py (фрагмент)"
with TestClient(app) as client:
    short = client.post("/articles", json={"title": "Коро", "source": "rbc.ua"})
    print(short.status_code, short.json())
    created = client.post("/articles", json=BUDGET)
    print(created.status_code, created.headers["X-Request-ID"], created.json())
    again = client.post("/articles", json=BUDGET)
    print(again.status_code, again.json())
    missing = client.get("/articles/немає-такої")
    print(missing.status_code, missing.json())
```

??? question "Подумай: це ті самі виклики, що й у простому Python. Які статуси тепер надрукуються? Чи буде у відповіді поле `id` з таблиці?"
    ```text
    $ python demos/first_test_client.py
    422 {'detail': [{'type': 'string_too_short', 'loc': ['body', 'title'], 'msg': 'String should have at least 5 characters', 'input': 'Коро', 'ctx': {'min_length': 5}}]}
    201 ecb8f37a31f349a9851faba489f3d0a7 {'slug': 'уряд-ухвалив-бюджет', 'title': 'Уряд ухвалив бюджет', 'source': 'rbc.ua'}
    409 {'detail': 'новина з таким slug уже є'}
    404 {'detail': 'новину не знайдено'}
    ```

    Тепер видно все, чого бракувало: `422` з точним місцем помилки (`loc: ['body', 'title']`), `201` для створення, `409` для дубля, `404` як відповідь, а не виняток. У заголовках — `X-Request-ID` від middleware. Поля `id` немає: `response_model=ArticleOut` відфільтрував його. Те саме побачить Тарас зі свого застосунку.

`TestClient` має інтерфейс `httpx.Client`: `get`, `post(json=...)`, `params=`, `headers=`, `cookies`, а відповідь — `status_code`, `json()`, `text`, `headers`. Застосунок крутиться в окремому потоці зі своїм циклом подій, тож тест лишається звичайною синхронною функцією. Параметри конструктора, корисні в тестах: `base_url`, `headers` (за замовчуванням для кожного запиту — так News Hub додає токен адміна), `raise_server_exceptions`, `follow_redirects`.

У Starlette 1.x `TestClient` працює на пакеті **`httpx2`**; зі старим `httpx` він ще працює, але з попередженням:

```text
StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
```

Тому в `requirements.txt` прикладу — обидва: `httpx2` для `TestClient`, `httpx` для `AsyncClient` (і як звичайний HTTP-клієнт).

### Що перевіряти у відповіді { #assertions }

```python title="tests/test_api.py (фрагменти)"
def test_create_then_get(client: TestClient) -> None:
    created = client.post("/articles", json=BUDGET)
    assert created.status_code == 201
    assert created.json() == {"slug": "уряд-ухвалив-бюджет", **BUDGET}
    assert client.get("/articles/уряд-ухвалив-бюджет").json()["title"] == BUDGET["title"]


@pytest.mark.parametrize(("body", "loc"), [
    ({"title": "Коро", "source": "rbc.ua"}, ["body", "title"]),           # min_length=5
    ({"title": "Уряд ухвалив бюджет", "source": "x" * 21}, ["body", "source"]),
    ({"title": "Уряд ухвалив бюджет"}, ["body", "source"]),               # поля немає
], ids=["short-title", "long-source", "missing-source"])
def test_invalid_body_is_422(client: TestClient, body: dict[str, str], loc: list[str]) -> None:
    response = client.post("/articles", json=body)
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == loc
```

Фікстура `client` дає готовий `TestClient` з тестовою базою і фейковою поштою — як саме, [нижче](#overrides).

??? question "Подумай: у відповіді `422` є і `msg` (`"String should have at least 5 characters"`), і `loc` (`["body", "title"]`). Що надійніше перевіряти в тесті і чому?"
    `loc`. Текст `msg` пише Pydantic, і він змінюється між версіями (формулювання, мова, деталі). Шлях до поля — частина контракту API: клієнт за ним знаходить, яке поле підсвітити червоним. Тест на `msg` почервоніє від оновлення бібліотеки, хоча API не змінився.

- **Статус і тіло разом.** `assert (response.status_code, response.json()) == (404, {"detail": "новину не знайдено"})` — одним рядком, і при падінні видно обидва.
- **`422` перевіряй за `loc`** (і `type`), а не за текстом `msg`.
- **`json=`, а не `data=`**: `data=` надішле форму, і ендпоінт з моделлю Pydantic відповість `422`.
- **Один сценарій — кілька запитів.** `test_duplicate_is_409_and_first_survives`: `201`, потім `409`, потім `GET` першої — `200`. Так перевіряється не лише код відповіді, а й те, що `ROLLBACK` після дубля не зачепив уже збережене.

## `dependency_overrides` { #overrides }

`TestClient` проводить запит крізь увесь застосунок — разом зі справжнім `get_db` і справжнім `get_mailer`. А нам потрібні тестова база, яку відкотять після тесту, і фейкова пошта, що нічого не надсилає.

??? question "Подумай: ендпоінт `digest(data, db: DbDep, mailer: MailerDep)` не знає, звідки береться `mailer`, — його дає `Depends(get_mailer)`. Що треба змінити, щоб у тесті там опинився `FakeMailer`, а код ендпоінта лишився тим самим?"
    Змінити не ендпоінт, а те, **яку функцію FastAPI викличе** замість `get_mailer`. Якби в FastAPI був словник «замість цієї залежності виклич ту», тест поклав би туди `get_mailer → lambda: fake`. Такий словник є — `app.dependency_overrides`.

`app.dependency_overrides` — звичайний словник на об'єкті застосунку: **ключ — оригінальна функція-залежність, значення — що викликати замість неї**. Перед кожним викликом залежності FastAPI заглядає в цей словник, тож код ендпоінтів не змінюється.

```python title="tests/conftest.py (фрагмент)"
@pytest.fixture
def client(db: Session, mailer: FakeMailer) -> Iterator[TestClient]:
    """API над тестовою сесією і фейковою поштою; lifespan запускається (with), підміни прибираються."""
    def test_get_db() -> Iterator[Session]:              # той самий контракт, що newsapp.api.get_db
        try:
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise

    app.dependency_overrides[get_db] = test_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

Тут разом працює все з попередніх розділів: фікстури `db` і `mailer` ([Фікстури](fixtures.md#basics-chain)), фейкова пошта ([Mock, stub і fake](test_doubles.md#spy-fake)), прибирання після `yield`.

| Правило | Чому |
|---|---|
| ключ — **той самий** об'єкт функції, що в `Depends(...)` | підміна шукається за `is`; копія чи обгортка з тим самим іменем не спрацює |
| підміна тримає **контракт** оригіналу | `test_get_db` так само робить `commit` і `rollback`; інакше тест перевіряє інший застосунок |
| підміна може мати власні параметри і `Depends` | FastAPI розв'язує її так само, як оригінал |
| значення — будь-що, що можна викликати | `lambda: mailer`, функція, **клас** (`BrokenMailer` — FastAPI викличе `BrokenMailer()`) |
| `clear()` після тесту | словник живе на об'єкті `app` між тестами |

Підміна діє на всі місця, де залежність використовується, включно з вкладеними (`Depends(get_db)` усередині іншої залежності). Підміняти можна і залежності, що повертають налаштування (`get_settings`), і клієнти зовнішніх сервісів — так у тестах з'являються фейки з [попередньої сторінки](test_doubles.md).

??? question "Подумай: `test_get_db` у фікстурі робить `commit` і `rollback`, хоча фікстура `db` все одно відкотить усю транзакцію після тесту. Навіщо ці рядки?"
    Щоб тест перевіряв **той самий** застосунок, що працює в продакшені. Справжній `get_db` після помилки робить `rollback`, і саме на цьому стоїть сценарій «дубль → `409`, а перша новина на місці». Підміна без `rollback` дала б інший результат, і тест перевіряв би поведінку, якої в продакшені немає. А `commit` тут закриває лише точку збереження, а не зовнішню транзакцію фікстури ([Тести з базою даних](test_databases.md#transaction-per-test)).

!!! warning "Підміна, яку не прибрали"
    Тест, що поставив `app.dependency_overrides[get_mailer] = BrokenMailer` і не прибрав, ламає всі наступні тести розсилки — і лише тоді, коли запускаються разом. Тому підміни ставлять у фікстурі з `yield` і `clear()` після нього. Тест у прикладі змінює підміну **всередині** фікстури `client`, тож її прибирання спрацює й для нього.

Зверни увагу: `test_unexpected_error_is_500_without_details` ([нижче](#server-errors)) ставить підміну `get_mailer` **після** того, як `with TestClient(app)` уже запустив застосунок, — і вона діє з наступного ж запиту. Це можливо, бо `get_mailer` — звичайна залежність: FastAPI викликає її заново для кожного запиту. З lifespan-залежністю так не вийде.

## Lifespan-залежності: підміна лише до старту { #lifespan-deps }

У кроці 1 сховище новин — не `app.state`, а **lifespan-залежність**:

```python title="steps/02_typing_pydantic/news_hub/api.py (фрагмент)"
def get_store() -> Iterator[NewsStore]:
    store = NewsStore()                  # при старті застосунку, до першого запиту
    yield store                          # тут сервер працює
    store.clear()                        # при зупинці


StoreDep = Annotated[NewsStore, Depends(get_store, scope="lifespan")]
```

`scope="lifespan"` (FastAPI 0.166+) означає: FastAPI викличе `get_store` **один раз при старті** застосунку, усі запити отримають той самий об'єкт, а код після `yield` виконається при зупинці. Побутова аналогія — комора в кав'ярні: її відчиняють уранці, до першого відвідувача, і весь день видають з неї те саме; звичайна залежність — це кава, яку варять заново на кожне замовлення. Як цю залежність зроблено і чому вона краща за глобальну змінну — [крок 1, «Сховище через `Depends` і lifespan-залежність»](../tutorials/01_fastapi_basics/depends_and_lifespan.md#depends).

Для тестів з цього випливає одне правило: **значення lifespan-залежності FastAPI бере при старті**. Отже, і підміну він читає при старті. Перевіримо на маленькому застосунку: пул з'єднань до SMTP — lifespan-залежність, ендпоінт `/pool` каже, який пул він отримав.

```python title="demos/lifespan_deps_override.py (фрагмент)"
def get_smtp_pool() -> Iterator[SmtpPool]:
    pool = SmtpPool("справжній SMTP")
    print(f"    [старт] відкрито пул: {pool.name}")
    yield pool
    print(f"    [зупинка] закрито пул: {pool.name}")


PoolDep = Annotated[SmtpPool, Depends(get_smtp_pool, scope="lifespan")]
app = FastAPI()


@app.get("/pool")
def which_pool(pool: PoolDep) -> dict[str, str]:
    return {"pool": pool.name}


def fake_pool() -> SmtpPool:
    print("    [старт] фейковий пул")
    return SmtpPool("фейк")
```

Спершу — підміна **до** `with TestClient(app)`, як у фікстурах кроку 2:

```python
app.dependency_overrides[get_smtp_pool] = fake_pool
try:
    with TestClient(app) as client:
        print("   ", client.get("/pool").json())
        print("   ", client.get("/pool").json(), "— другий запит, пул той самий, нового старту немає")
finally:
    app.dependency_overrides.clear()
```

??? question "Подумай: скільки разів надрукується «[старт] фейковий пул» на два запити?"
    Один раз — при старті, а не на кожен запит:

    ```text
    $ python demos/lifespan_deps_override.py
    1. підміна ДО with TestClient(app)
        [старт] фейковий пул
        {'pool': 'фейк'}
        {'pool': 'фейк'} — другий запит, пул той самий, нового старту немає
    ```

    Справжній `get_smtp_pool` не виконався зовсім: рядка «відкрито пул: справжній SMTP» немає. Підміну FastAPI прочитав саме тоді, коли запускав lifespan-залежності.

Тепер — та сама підміна, але **після** старту, усередині `with`, як ми робили з `get_mailer`:

```python
with TestClient(app) as client:
    app.dependency_overrides[get_smtp_pool] = fake_pool
    print("   ", client.get("/pool").json())
```

??? question "Подумай: з `get_mailer` підміна всередині `with` спрацювала з наступного запиту. Що відповість `/pool` тут?"
    Справжній пул:

    ```text
    2. підміна ПІСЛЯ старту — усередині with
        [старт] відкрито пул: справжній SMTP
        {'pool': 'справжній SMTP'}
        [зупинка] закрито пул: справжній SMTP
    ```

    Пул створено на вході в `with` — ще до того, як тест поклав підміну. Усі запити цього старту отримують уже створений об'єкт, і словник `dependency_overrides` для нього більше ніхто не читає. Комору відчинили вранці — заміна постачальника о другій дня на сьогоднішні запаси не вплине.

А підміна лишилася в словнику: тест забув `clear()`. Що побачить **наступний** старт?

```text
3. наступний старт — підміна, що лишилась у словнику, уже діє
    [старт] фейковий пул
    {'pool': 'фейк'}
```

Підміна «запізнилась» на один старт — і «протекла» в наступний. Саме так тест, що поставив підміну не вчасно й не прибрав, ламає не себе, а сусіда.

Останній випадок — `TestClient` без `with`:

```text
4. TestClient без with — lifespan не запущено
    DependencyScopeError: Lifespan dependency <function get_smtp_pool at 0x7062915822a0> was not initialized. Register it before startup and run the application's lifespan. In tests, use TestClient as a context manager.
```

FastAPI одразу каже, що сталося і що робити: lifespan-залежність не створено, бо старту не було; «у тестах користуйся `TestClient` як контекстним менеджером».

Звідси — фікстура для lifespan-залежності. Саме так влаштовано тест кроку 1, де підміняється скрапер:

```python title="steps/02_typing_pydantic/tests/test_api.py (фрагмент)"
@pytest.fixture
def client() -> Iterator[TestClient]:
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:          # with → спрацює lifespan: нове порожнє сховище
        yield c
    app.dependency_overrides.clear()
```

- **Спершу підміни, потім `with`.** Для звичайних залежностей (як `get_scrapers`) порядок не важливий, для lifespan-залежностей — обов'язковий. Тож простіше завжди ставити всі підміни до `with`.
- **Кожен `with` — новий старт.** `get_store` викликається знову, і кожен тест отримує нове порожнє сховище — тести не бачать даних одне одного ([крок 1, «підміна в тестах»](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)).
- **Підміна lifespan-залежності** — `app.dependency_overrides[get_store] = lambda: fake` до `with`. Підміна може бути звичайною функцією без `yield`: прибирати за фейком нічого.

| | звичайна залежність (`get_mailer`, `get_db`) | lifespan-залежність (`Depends(get_store, scope="lifespan")`) |
|---|---|---|
| коли FastAPI її викликає | на кожен запит | один раз при старті (`with TestClient(app)`) |
| коли читає `dependency_overrides` | на кожен запит | при старті |
| підміна всередині `with` | діє з наступного запиту | не діє до наступного старту |
| `TestClient(app)` без `with` | запит пройде, якщо залежність не потребує `lifespan` | `DependencyScopeError` |

### Чому в кроках 4–12 частина ресурсів лишається в `app.state` { #app-state-resources }

Lifespan-залежність отримує той, хто оголосив її в параметрах через `Depends`: ендпоінт або інша залежність. Але в News Hub є код, що працює **поза** ендпоінтами: middleware (rate limit та інвалідація кешу в кроці 4 самі викликають `get_redis(request)`, а та читає `request.app.state.redis` — [`steps/04_middleware_redis/news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py)) і фонові задачі, які функція `lifespan` запускає через `asyncio.create_task` (збирач новин у [`steps/12_ci_cd/news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/news_hub/api.py) отримує `app.state.redis` і `app.state.llm`). `Depends` для них не працює. Тому спільні ресурси — клієнт Redis, HTTP-клієнти, LLM — у кроках 4–12 свідомо створює функція `lifespan` і кладе в `app.state`, а ендпоінти беруть їх через звичайні залежності на кшталт `get_mailer` у прикладі.

Для тестів це означає дві різні техніки:

- **ресурс з `app.state` для ендпоінтів** — підміняють залежність, що його читає (`get_mailer`, `get_db`, `get_llm_client`); вона звичайна, тож підміна діє на кожен запит;
- **ресурс з `app.state` для middleware і фонових задач** — `dependency_overrides` до нього не дістає: middleware викликає `get_redis(request)` як звичайну функцію, без `Depends`, і словник підмін FastAPI тут не задіяний. Його підміняють там, де він створюється: змінна середовища перед стартом (`REDIS_URL` на fakeredis чи тестовий Redis), підмінена фабрика, або залежність-«фабрика», яку фонова задача теж отримує ззовні (`get_session_factory` у [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py)).

### Справжні залежності теж треба виконати { #real-dependencies }

Підмінений `get_db` не виконується в жодному тесті, що використовує `client`.

??? question "Подумай: хтось видалив з `get_db` рядок `session.commit()`. Які з тестів, що працюють через фікстуру `client`, почервоніють?"
    Жоден. Усі вони йдуть через `test_get_db` — підміну з власним `commit`. Справжній `get_db` у них не викликається, тож помилку в ньому вони не бачать. У продакшені жодна новина не збережеться, а тести зелені.

Тому хоча б один тест іде без підмін:

```python title="tests/test_api.py (фрагмент)"
def test_lifespan_creates_real_dependencies() -> None:
    """Без підмін: справжній lifespan, справжній get_db (SQLite у пам'яті застосунку)."""
    with TestClient(app) as c:
        assert isinstance(app.state.mailer, SmtpMailer)
        assert c.post("/articles", json=BUDGET).status_code == 201
        assert c.get("/articles/уряд-ухвалив-бюджет").status_code == 200     # COMMIT справжнього get_db
    with TestClient(app) as c:                                                    # новий старт — нова база
        assert c.get("/articles/уряд-ухвалив-бюджет").status_code == 404
```

Другий `GET` у новому запиті бачить новину лише тому, що справжній `get_db` зробив `COMMIT`. А новий старт застосунку — нова база в пам'яті. Чого цей тест ще не перевіряє, показує покриття: справжній `get_mailer` не викликає жоден тест ([Покриття і якість тестів](quality.md#coverage)).

## `lifespan` у тестах { #lifespan }

З lifespan-залежністю FastAPI одразу каже `DependencyScopeError`. З класичним `lifespan` і `app.state` помилка підступніша. `TestClient(app)` **без** `with` не запускає `lifespan`. Запити працюють, але все, що `lifespan` кладе в `app.state`, відсутнє:

```python title="demos/test_client_pitfalls.py (фрагмент)"
def test_without_with_no_lifespan() -> None:
    client = TestClient(app)
    assert client.post("/digest", json={"subscribers": ["olena@example.com"]}).status_code == 200
```

```text
$ pytest -q demos/test_client_pitfalls.py
E           KeyError: 'session_factory'
newsapp/api.py:43: in request_id
newsapp/api.py:50: in get_db
E           AttributeError: 'State' object has no attribute 'session_factory'
FAILED demos/test_client_pitfalls.py::test_without_with_no_lifespan - Attribu...
```

`httpx.ASGITransport` `lifespan` не запускає взагалі. Подивимось, як падає такий тест.

??? question "Подумай: тест з `ASGITransport` без `lifespan` запускаємо двічі — окремо і після інших тестів файлу. Чи буде помилка однаковою?"
    Ні:

    ```text
    $ pytest -q demos/test_client_pitfalls.py -k asgi
    E           AttributeError: 'State' object has no attribute 'session_factory'
    1 failed, 2 deselected in 1.24s
    $ pytest -q demos/test_client_pitfalls.py
    E       sqlalchemy.exc.OperationalError: (sqlite3.OperationalError) no such table: articles
    FAILED demos/test_client_pitfalls.py::test_asgi_transport_without_lifespan - ...
    ```

    Окремо — чесна помилка: `app.state` порожній. Після іншого тесту `app.state` уже не порожній: там лишилася фабрика сесій від минулого `lifespan`, чий engine уже закрито, а база в пам'яті зникла. Тест бачить «напівживий» стан і падає не там, де помилка, — з `no such table`.

`app.state` — атрибут об'єкта `app`, і він переживає тест. Висновок той самий, що для lifespan-залежностей: `lifespan` у кожному тесті запускає фікстура.

```python title="tests/test_async_api.py (фрагмент)"
@pytest_asyncio.fixture
async def aclient() -> AsyncIterator[httpx.AsyncClient]:
    """ASGITransport lifespan не запускає — запускаємо його самі."""
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
```

`app.router.lifespan_context(app)` — той самий `lifespan`, що запускає uvicorn. Альтернатива — пакет `asgi-lifespan` (`LifespanManager(app)`), який ще й перевіряє, що старт і зупинка завершились вчасно.

## Помилка сервера: `500` і `raise_server_exceptions` { #server-errors }

??? question "Подумай: пошта кидає `RuntimeError("SMTP пароль: hunter2")`, і `send_digest` його не ловить (ловить лише `ConnectionError`). Що отримає тест, який чекає `status_code == 500`?"
    Не `500`, а сам виняток: `TestClient` за замовчуванням **передає** необроблений виняток застосунку в тест.

    ```text
    $ pytest -q demos/test_client_pitfalls.py
    newsapp/api.py:43: in request_id
    newsapp/api.py:114: in digest
    newsapp/digest.py:15: in send_digest
    >       raise RuntimeError("SMTP пароль: hunter2")
    E       RuntimeError: SMTP пароль: hunter2
    FAILED demos/test_client_pitfalls.py::test_server_exception_reaches_the_test
    ```

Для налагодження це зручно: видно трасування з місцем помилки. Але так не перевірити, що **клієнт** отримує: чи це `500`, і чи не потрапили в тіло подробиці. Для цього — `raise_server_exceptions=False`:

```python title="tests/test_api.py (фрагмент)"
class BrokenMailer:
    def send(self, to: str, subject: str, body: str) -> str:
        raise RuntimeError("SMTP пароль: hunter2")        # не ConnectionError — send_digest не ловить


def test_unexpected_error_is_500_without_details(client: TestClient) -> None:
    app.dependency_overrides[get_mailer] = BrokenMailer
    client.post("/articles", json=BUDGET)
    quiet = TestClient(app, raise_server_exceptions=False)        # відповідь 500, а не виняток у тесті
    response = quiet.post("/digest", json={"subscribers": ["olena@example.com"]})
    assert (response.status_code, response.text) == (500, "Internal Server Error")
    assert "hunter2" not in response.text
    assert "X-Request-ID" not in response.headers      # 500 формує ServerErrorMiddleware — зовні нашого middleware
```

Другий клієнт не входить у `with` — `lifespan` уже запустив `client`, і `quiet` працює з тим самим `app` та тими самими підмінами. `ServerErrorMiddleware` Starlette відповідає `500` з текстом `Internal Server Error`, без трасування (поки не увімкнено `debug=True`). Тест фіксує саме це: секрет з повідомлення винятку не дійшов до клієнта.

`httpx.ASGITransport` має такий самий перемикач: `ASGITransport(app=app, raise_app_exceptions=False)`.

## Middleware { #middleware }

Middleware тестують запитами через клієнт: він проходить увесь ланцюг, як і справжній запит. Це те, чого не бачив прямий виклик функції в [простому Python](#plain-python).

```python title="tests/test_api.py (фрагмент)"
@pytest.mark.parametrize(("sent", "kept"), [
    ("abc-123", True),
    ("", False),                              # немає — генеруємо
    ("x" * 65, False),                        # задовгий
    ("<script>alert(1)</script>", False),     # потрапив би в журнали як є
], ids=["valid", "missing", "too-long", "unsafe-chars"])
def test_request_id_middleware(client: TestClient, sent: str, kept: bool) -> None:
    rid = client.get("/health", headers={"X-Request-ID": sent}).headers["X-Request-ID"]
    if kept:
        assert rid == sent
    else:
        assert rid != sent and len(rid) == 32
```

??? question "Подумай: Тарас просив `X-Request-ID` у **кожній** відповіді. У тесті `500` вище є рядок `assert "X-Request-ID" not in response.headers`. Чому заголовка там немає?"
    Бо необроблений виняток пролітає крізь `call_next` у middleware `request_id` — до рядка `response.headers["X-Request-ID"] = rid` справа не доходить. Відповідь `500` формує `ServerErrorMiddleware`, що стоїть **зовні** всіх middleware застосунку. Тест чесно фіксує цю межу: обіцянку «у кожній відповіді» застосунок поки не виконує.

- Перевір обидва шляхи: заголовок прийнято і замінено. Значення, яке приходить від клієнта і потрапляє в журнали, — вхідні дані, і їх перевіряють так само, як тіло.
- Перевір відповіді з помилками. У прикладі `X-Request-ID` є у відповідях `404` і `422`, а в `500` від необробленого винятку — **немає**. Якщо id потрібен і там (щоб знайти запит у журналі), потрібен обробник `@app.exception_handler(Exception)` або ASGI-middleware, що сам ловить виняток. Порядок, у якому middleware бачать запит і відповідь, — у [Частині VI](../06_middleware_cache_jobs/README.md).
- Middleware, що залежить від часу чи лічильника (rate limit), тестують ще й одночасними запитами — для цього потрібен `AsyncClient` ([крок 5, «rate limit під одночасними запитами»](../tutorials/05_api_testing/async_client.md#rate-limit)).

## `httpx.AsyncClient` + `ASGITransport` { #async-client }

`TestClient` надсилає запити по одному. Чи видає middleware **різні** id двадцятьом одночасним запитам — так не перевірити.

```python title="tests/test_async_api.py (фрагмент)"
pytestmark = pytest.mark.asyncio


async def test_concurrent_requests_get_distinct_ids(aclient: httpx.AsyncClient) -> None:
    responses = await asyncio.gather(*(aclient.get("/health") for _ in range(20)))
    assert {r.status_code for r in responses} == {200}
    assert len({r.headers["X-Request-ID"] for r in responses}) == 20
```

- `base_url="http://test"` — будь-яка адреса; без неї відносні шляхи `"/health"` не працюють.
- `pytestmark = pytest.mark.asyncio` на рівні модуля ставить маркер усім тестам файлу. Без `pytest-asyncio` (або `anyio`) pytest не виконує `async def`-тести.
- Синхронні ендпоінти (`def`) FastAPI і тут виконує в пулі потоків, тож «той самий цикл подій» стосується async-коду застосунку й тесту, а не всього.

`AsyncClient` потрібен, коли тест має робити одночасні запити або `await`-ити async-стан застосунку (Redis-клієнт з `app.state`). Для решти — `TestClient`: переписувати робочі синхронні тести немає потреби. Як це виглядає з Redis і rate limit, з діаграмою порядку подій, — [крок 5, «API асинхронно»](../tutorials/05_api_testing/async_client.md).

```text
$ pytest -q tests/test_api.py tests/test_async_api.py
19 passed in 0.75s
```

## У News Hub { #news-hub }

- **Сховище кроку 1 — lifespan-залежність.** Тести кроку 1 ставлять підміну до `with TestClient(app)`, і кожен `with` дає нове порожнє сховище ([крок 1, «підміна в тестах»](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)).
- **Підміни бази, фонових задач і скрапера** — в одному місці, клас `TestDatabase.install()`: `get_db`, `get_session_factory` (фонові задачі пишуть у тестову базу), `get_scrapers` (заглушка замість мережі) — [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py), [крок 5](../tutorials/05_api_testing/async_client.md#test-database).
- **Клієнт адміна і анонім.** `anon` — `TestClient` без токена; `client` — той самий клієнт з `Authorization: Bearer …` у `headers` за замовчуванням ([крок 8](../tutorials/08_security/index.md)).
- **`raise_server_exceptions=False`** — у тесті, де падає `COMMIT` (`broken_commit_db` кидає виняток після `yield`, у [`tests/integration/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_crud.py)): клієнт має отримати `500`.
- **Зламана залежність замість зламаної бази.** Тести `/health/ready` підміняють `get_db` сесією до SQLite-файлу в неіснуючій папці, а `get_redis` — клієнтом на порт, де ніхто не слухає. Так перевіряється `503`, і те, що шлях до бази не потрапив у відповідь (`"secret-name" not in response.text`) — [`tests/integration/test_health.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_health.py).
- **`lifespan` з `portal`.** `TestClient` запускає застосунок у своєму циклі подій, тож async-виклики (`create_tables`, `redis.flushdb`) фікстура робить через `c.portal.call(...)` — [крок 5](../tutorials/05_api_testing/async_client.md#task).
- **Підміна LLM для API** — фікстура `fake_llm` ставить `dependency_overrides[get_llm_client]` і прибирає лише свій ключ (`pop`), не чіпаючи підмін бази ([крок 7](../tutorials/07_llm_api/endpoints_and_tests.md#tests)).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| ендпоінт викликають як функцію | валідація, статуси, middleware, залежності не перевірені | запити через `TestClient` |
| `TestClient(app)` без `with` | `lifespan` не запущено: `'State' object has no attribute …` або `DependencyScopeError` | `with TestClient(app) as client:` у фікстурі |
| підміна lifespan-залежності всередині `with` | не діє до наступного старту, а потім «протікає» в інший тест | підміни — до `with`, `clear()` — після |
| `ASGITransport` без `lifespan_context` | те саме, або «напівживий» `app.state` з минулого тесту | `async with app.router.lifespan_context(app):` |
| підміна без `clear()` | ламає наступні тести, лише в загальному прогоні | фікстура з `yield` і `clear()` |
| ключ підміни — не той об'єкт | підміна мовчки не діє, тест іде в справжню базу | імпортуй ту саму функцію, що в `Depends` |
| підміна без `commit`/`rollback` оригіналу | тест перевіряє не той застосунок | тримай контракт оригіналу |
| усі тести з підмінами | справжній `get_db` не виконується ніколи | хоча б один тест без підмін |
| очікування `500` з клієнтом за замовчуванням | тест падає з винятком застосунку | `raise_server_exceptions=False` |
| `data=` замість `json=` | `422`: тіло прийшло формою | `json=` |
| перевірка тексту `msg` у `422` | ламається з новою версією Pydantic | перевіряй `loc` і `type` |

## Налагодження { #debugging }

- **Невідомо, що повернув сервер:** `print(response.status_code, response.headers, response.text)` — до `assert`; pytest покаже вивід для тесту, що впав.
- **Виняток застосунку «губиться» за `500`:** прибери `raise_server_exceptions=False` — трасування з'явиться в тесті.
- **Підміна не діє:** `print(app.dependency_overrides)` у тесті — ключ має бути тим самим об'єктом, що в сигнатурі ендпоінта (`is`). Для lifespan-залежності перевір ще й **коли** поставлено підміну: до `with` чи всередині.
- **`DependencyScopeError: Lifespan dependency … was not initialized`** — запит без старту: `TestClient` без `with` або `ASGITransport` без `lifespan_context`.
- **Тест проходить окремо, падає разом:** шукай `app.state` і `app.dependency_overrides` — вони живуть на одному об'єкті `app` для всіх тестів процесу.
- **`RuntimeError: ... attached to a different loop`** в async-тестах — ресурс (клієнт Redis, engine) створено в одному циклі подій, а використано в іншому. Створюй їх у фікстурі того самого scope, що й цикл (`asyncio_default_fixture_loop_scope`).

## Безпека { #security }

- **Тест на `500` перевіряє, що подробиці не витекли:** текст винятку, SQL, шлях до файлу, рядок підключення.
- **Тестові секрети — явні й несправжні.** `JWT_SECRET`, паролі й токени в тестах задають у `conftest.py` значеннями на кшталт `test-…`, а не читають з `.env` розробника.
- **Перевіряй і відмову, і доступ.** Для захищених ендпоінтів — тест без токена (`401`), з чужими правами (`403`) і з правильним токеном.
- **Заголовки від клієнта — вхідні дані**: `X-Request-ID`, `X-Forwarded-For` теж перевіряють тестами на межові й шкідливі значення.

## Перевір себе { #questions }

1. Що не перевіряє тест, який викликає функцію ендпоінта напряму? Назви чотири речі.
2. Чим `TestClient` відрізняється від справжнього HTTP-запиту до uvicorn?
3. Що станеться з `app.state`, якщо створити `TestClient(app)` без `with`? А з lifespan-залежністю?
4. Чому тест з `ASGITransport` без `lifespan` упав по-різному окремо і разом з іншими?
5. Що є ключем у `app.dependency_overrides`? Що буде, якщо підставити туди копію функції?
6. Чому підміна `get_mailer` всередині `with` діє, а підміна lifespan-залежності — ні?
7. Чому в кроках 4–12 Redis і LLM лежать у `app.state`, а не в lifespan-залежностях?
8. Чому `test_get_db` у прикладі робить `commit` і `rollback`, хоча транзакцію все одно відкотить фікстура?
9. Навіщо `raise_server_exceptions=False`, якщо без нього видно трасування?
10. Коли брати `httpx.AsyncClient`, а коли — `TestClient`?
11. Чому `422` краще перевіряти за `loc`, а не за `msg`?

??? success "Відповіді"

    1. Валідацію тіла й параметрів, коди відповіді й `response_model`, middleware, справжні залежності й `lifespan`, обробку помилок (`500`).
    2. Немає мережі й сервера: клієнт викликає ASGI-застосунок як функцію, але через увесь стек — маршрути, залежності, middleware, обробники помилок.
    3. `lifespan` не виконається, і все, що він кладе в `app.state`, буде відсутнє: `AttributeError: 'State' object has no attribute …`. Lifespan-залежність не буде створена: `DependencyScopeError`.
    4. `app.state` живе на об'єкті `app`: після іншого тесту там лишилась фабрика сесій від минулого `lifespan` з уже закритою базою — звідси `no such table`.
    5. Оригінальна функція-залежність, порівняння — за ідентичністю. Копія не спрацює, і запит піде в справжню залежність.
    6. `get_mailer` FastAPI викликає на кожен запит і щоразу заглядає в `dependency_overrides`. Lifespan-залежність створюється один раз при старті, і підміну FastAPI читає саме тоді.
    7. Ними користуються middleware і фонові задачі, які не отримують аргументів через `Depends`; `app.state` доступний їм напряму.
    8. Щоб тест перевіряв той самий контракт, що в продакшені: `409` після `rollback` і збережена перша новина — саме це й перевіряється.
    9. Щоб перевірити, що отримує клієнт: статус `500` і відсутність подробиць у тілі.
    10. `AsyncClient` — для одночасних запитів і `await` до async-стану застосунку; решта — `TestClient`.
    11. Текст повідомлень Pydantic змінюється між версіями; шлях до поля і тип помилки — стабільні.

## Що далі { #next }

[Тести з базою даних у pytest: SQLite чи PostgreSQL](test_databases.md) — що стоїть за фікстурою `db` і чому SQLite у пам'яті — не та сама база.

**Джерела:** FastAPI — [Testing](https://fastapi.tiangolo.com/tutorial/testing/), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/), [Testing Lifespan Dependencies](https://fastapi.tiangolo.com/advanced/testing-lifespan/), [Async Tests](https://fastapi.tiangolo.com/advanced/async-tests/); Starlette — [Test Client](https://starlette.dev/testclient/); HTTPX — [ASGI transport](https://www.python-httpx.org/advanced/transports/#asgi-transport); [pytest-asyncio](https://pytest-asyncio.readthedocs.io/); [asgi-lifespan](https://github.com/florimondmanca/asgi-lifespan).
