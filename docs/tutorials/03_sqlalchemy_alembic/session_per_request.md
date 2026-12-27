---
title: "FastAPI get_db: сесія SQLAlchemy на кожен запит"
description: "Як написати залежність get_db у FastAPI: сесія з yield, commit до відповіді, rollback після помилки, add, flush і commit та навіщо scope=function."
---

# FastAPI get_db: сесія SQLAlchemy на кожен запит

**Коротко.** `get_db` – це залежність з `yield`: до нього відкриває сесію, після робить `commit`, а в разі помилки `rollback`. Одна сесія й одна транзакція на запит. З FastAPI 0.118 додай `scope="function"`, інакше `commit` станеться вже після відповіді, і клієнт отримає успіх для незбережених даних.

> Крок 3 · розділ 3 з 6. Код: [`news_hub/db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py), [`tests/test_crud.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/test_crud.py).
> Теорія: [Залежності: коли виконується код після `yield`](../../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, що таке транзакція і чому один HTTP-запит — це одна сесія й одна транзакція. Ти побачиш, як залежність з `yield` відкриває сесію, робить COMMIT або ROLLBACK і закриває її. Ти розрізниш `add`, `flush` і `commit`. І дізнаєшся про пастку свіжих версій FastAPI: без `scope="function"` клієнт може отримати «201 Created» для даних, яких у базі немає.

## Задача { #task }

Кожен HTTP-запит щось змінює в базі: збір додає новини, `PATCH` міняє категорію, `DELETE` видаляє. Від цих змін ми хочемо трьох речей:

- усі зміни одного запиту мають пройти **разом або ніяк** — без половини збереженого;
- помилка в ендпоінті має скасувати все, що він устиг змінити;
- клієнт має отримувати `200`/`201` лише тоді, коли дані **справді збережено**.

Перші дві вимоги звучать очевидно. Третя — ні. Наприкінці розділу ти побачиш запуск, де клієнт отримав `201 Created`, хоча збереження впало. І побачиш, що решта 31 тест цього не помітили.

## Ідея: квитанція після зарахування { #idea }

Уяви банківський переказ: зняти 100 гривень з одного рахунку й зарахувати на інший.

??? question "Подумай: що має статися, якщо зняти гроші вдалося, а зарахувати — ні?"
    Зняття має **скасуватися**. Інакше гроші зникнуть. Обидві дії мають пройти разом або не пройти зовсім.

    Саме це база дає через **транзакцію**. Зміни в межах транзакції не видні іншим і не остаточні, поки не прозвучить `COMMIT` («зафіксувати все»). `ROLLBACK` («відкотити») скасовує їх усі разом.

??? question "Подумай: коли касир має видати квитанцію «переказ виконано» — до того, як банк зафіксував переказ, чи після?"
    Після. Квитанція до фіксації — це обіцянка, яку банк може не виконати. Якщо фіксація впаде, клієнт піде з квитанцією на гроші, яких ніхто не переказав.

    У нашому API квитанція — це відповідь `200`/`201`. Отже, **COMMIT має статися до відповіді**. Це і є третя вимога із задачі.

Тепер переведемо це на мову коду. Нам потрібне місце, яке:

1. на початку запиту відкриває сесію (робочий стіл з транзакцією);
2. дає її ендпоінту;
3. коли ендпоінт закінчив, робить COMMIT, а якщо він упав — ROLLBACK;
4. закриває сесію й повертає з'єднання в пул;
5. і все це — **до** того, як клієнт отримає відповідь.

## Зміна 1: `get_db` — сесія й транзакція на запит { #get-db }

!!! tip "Інтерактивна схема"
    [Сесія бази на запит: SELECT, INSERT, COMMIT / ROLLBACK, міграція](../../interactive/db_session_flow.html){ target=_blank }

У FastAPI таке місце — це залежність з `yield`:

```python title="news_hub/db.py"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: одна сесія (і одна транзакція) на HTTP-запит.

    Ендпоінт відпрацював без винятку → COMMIT; виняток → ROLLBACK; у будь-якому разі сесія закривається.
    """
    async with SessionFactory() as session:
        try:
            yield session                # тут виконується ендпоінт
            await session.commit()       # ендпоінт без винятку → COMMIT
        except Exception:
            await session.rollback()     # виняток → ROLLBACK
            raise
```

Рядок за рядком:

1. `async with SessionFactory() as session` — відкрити сесію. Вихід з блоку `async with` закриє її за будь-якого результату й поверне з'єднання в пул.
2. `yield session` — віддати сесію ендпоінту. На цьому рядку `get_db` **зупиняється** і чекає, поки ендпоінт відпрацює.
3. `await session.commit()` — сюди ми потрапляємо, лише якщо ендпоінт завершився без винятку.
4. `except Exception` → `rollback()` → `raise` — якщо ендпоінт кинув виняток, скасувати зміни і передати виняток далі, щоб FastAPI відповів помилкою.

`get_db` — **генератор**, а не звичайна функція: у ній є `yield`. Тому анотація `AsyncIterator[AsyncSession]`, а не `AsyncSession`. FastAPI виконує код до `yield`, передає сесію в ендпоінт, а коли ендпоінт завершився — продовжує генератор з місця після `yield`.

Покроково, що відбувається з запитом:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S0 ["1. до yield"]
        direction LR
        a0["SessionFactory()"] --> a1["сесія відкрита<br>з'єднання з пулу"]
    end
    subgraph S1 ["2. yield session"]
        direction LR
        b0["get_repo(session)"] --> b1["ендпоінт:<br>repo.find / add / setattr"]
    end
    subgraph S2 ["3. ендпоінт завершився"]
        direction LR
        c0{"виняток?"} -- ні --> c1["commit()<br>зміни остаточні"]
        c0 -- так --> c2["rollback()<br>зміни скасовано"]
    end
    subgraph S3 ["4. вихід з async with"]
        direction LR
        d0["сесія закрита"] --> d1["з'єднання<br>повернулось у пул"]
    end
    S0 --> S1 --> S2 --> S3

    class a0,b0,b1,d0 step
    class a1,d1 success
    class c0 decision
    class c1 success
    class c2 error
```

??? question "Подумай: ендпоінт `DELETE /api/news/{news_id}` отримує і `RepoDep`, і `RowDep`. Обидві залежності зрештою просять сесію через `get_db`. Скільки сесій відкриється на один запит?"
    **Одна.** FastAPI викличе `get_db` **один раз** на запит і дасть обом ту саму сесію: результат залежності кешується в межах запиту. Тому «знайти рядок» і «видалити рядок» — одна транзакція.

    Якби сесій було дві, рядок шукали б в одній транзакції, а видаляли в іншій. Це два різні «робочі столи», і об'єкт з одного не можна просто так видалити через інший.

Тепер простежимо шлях `PATCH /api/news/7` з тілом `{"category": "Економіка"}` у часі:

```mermaid
sequenceDiagram
    participant C as Клієнт
    participant F as FastAPI
    participant G as get_db
    participant R as NewsRepository
    participant DB as PostgreSQL

    C->>F: PATCH /api/news/7 {"category": "Економіка"}
    F->>G: відкрити сесію
    F->>R: get(7)
    R->>DB: SELECT … WHERE id = 7
    DB-->>R: рядок
    F->>F: row.category = "Економіка"
    F->>G: ендпоінт завершився без винятку
    G->>DB: UPDATE news SET category=…, потім COMMIT
    DB-->>G: OK
    G-->>F: сесію закрито
    F-->>C: 200 {"id": 7, "category": "Економіка", …}
```

??? question "Подумай: ендпоінт `update_news` лише присвоює `row.category = ...` і не викликає ні `UPDATE`, ні `commit()`. Звідки ж у базі береться `UPDATE`?"
    Сесія **відстежує** всі об'єкти, які вона завантажила. Вона пам'ятає, якими вони були, і бачить, що атрибут змінився. Під час `commit()` у `get_db` сесія сама відправляє `UPDATE` для змінених об'єктів.

    Тому ендпоінт працює з новиною як зі звичайним Python-об'єктом, а SQL пише сесія.

## Зміна 2: `flush` — SQL зараз, COMMIT потім { #flush }

Між «змінити об'єкт» і «зафіксувати транзакцію» є ще проміжний крок — `flush`. `SessionFactory` створено з `autoflush=False`, а `BaseRepository.add` викликає `flush()` явно:

```python title="news_hub/repository.py (фрагмент)"
async def add(self, obj: ModelT) -> ModelT:
    self._session.add(obj)
    await self._session.flush()      # INSERT зараз, щоб отримати id і помилки обмежень; COMMIT — у get_db
    return obj
```

Щоб побачити, що робить кожен крок, виконаємо три операції на SQLite в пам'яті (з папки кроку). Створимо новину, додамо її в сесію, зробимо `flush`, а потім спробуємо додати ще одну з тим самим `url`:

```python
row = NewsRow(url="https://www.rbc.ua/ukr/news/a.html", title="Заголовок першої новини",
              source="rbc.ua", lang="uk", category="Новини")
session.add(row)
print("після add:  ", row.id, row.scraped_at)
await session.flush()
print("після flush:", row.id, row.scraped_at)
session.add(NewsRow(url="https://www.rbc.ua/ukr/news/a.html", title="Той самий url удруге",
                    source="rbc.ua", lang="uk", category="Новини"))
try:
    await session.flush()
except IntegrityError as error:
    print("друга flush:", type(error).__name__, str(error.orig))
```

??? question "Подумай: які `id` і `scraped_at` будуть одразу після `add`? А після `flush`? І на якому рядку база помітить дублікат `url`?"
    ```text
    після add:   None None
    після flush: 1 2026-12-09 22:16:00
    друга flush: IntegrityError UNIQUE constraint failed: news.url
    ```

    Після `add` об'єкт лише лежить у сесії: SQL ще не було, тож `id` і `scraped_at` порожні. Їх дає база. Після `flush` `INSERT` пішов у базу, і вона повернула `id` і час збору. Дублікат база помітила на другій `flush` — у момент, коли `INSERT` до неї дійшов.

Отже, три операції роблять різне:

| Операція | Що робить |
|---|---|
| `session.add(obj)` | лише запам'ятовує об'єкт у сесії; SQL ще немає |
| `await session.flush()` | відправляє `INSERT` у базу **в межах відкритої транзакції**: база дає `id`, `scraped_at` і перевіряє `UNIQUE` |
| `await session.commit()` | робить транзакцію остаточною |

`flush` — не COMMIT. Після `flush` зміни ще можна відкотити: якщо далі в ендпоінті станеться виняток, `get_db` зробить ROLLBACK, і рядок зникне.

??? question "Подумай: навіщо `flush` в `add`, якщо COMMIT однаково буде в `get_db`?"
    Дві причини:

    1. **Помилку `UNIQUE` видно в ендпоінті.** `create_news` ловить `IntegrityError` і повертає `409` ([розділ 5](crud.md#create)). Без `flush` ендпоінт її не побачив би: `INSERT` пішов би в базу лише під час COMMIT у `get_db`, коли `try/except` в ендпоінті вже позаду.
    2. **У відповіді потрібні `id` і `scraped_at`.** Їх дає база, тобто лише після `INSERT`.

Другу причину перевірили напряму: прибрали `flush()` з `add` у копії кроку. `POST /api/news` став `500` уже на першій новині:

```text
fastapi.exceptions.ResponseValidationError: 2 validation errors:
  {'type': 'int_type', 'loc': ('response', 'id'), 'msg': 'Input should be a valid integer', 'input': None}
  {'type': 'datetime_type', 'loc': ('response', 'scraped_at'), 'msg': 'Input should be a valid datetime', 'input': None}
```

```text
5 failed, 27 passed
```

Упали 5 тестів CRUD — усі, що створюють новину через `POST /api/news`. Це той самий `None`, що ми бачили вище «після add»: відповідь `NewsOut` вимагає `id: int`, а отримала `None`.

`autoflush=False` означає, що сесія сама не робить `flush` перед кожним запитом до бази. Ми вирішуємо явно, де SQL має піти в базу, — у `add` і `delete` репозиторію.

## Зміна 3: `scope="function"` — COMMIT до відповіді { #scope }

Тепер повернімося до квитанції. Коли саме FastAPI виконує код після `yield` — до відправлення відповіді чи після?

!!! danger "З FastAPI 0.118 код після `yield` за замовчуванням іде вже після відповіді"
    До FastAPI 0.118 код після `yield` виконувався **до** відповіді. З 0.118 за замовчуванням — **після**: клієнт отримує `200`/`201` ще до COMMIT. Якщо COMMIT не вдасться (обрив з'єднання, обмеження, що перевіряється при COMMIT), клієнт уже почув «збережено», а даних немає.

    `Depends(get_db, scope="function")` (є з FastAPI 0.121; у `requirements.txt` межа вища — `fastapi>=0.166`, бо кроки 8+ користуються `max_body_size`) завершує залежність **до** відправлення відповіді.

Тобто за замовчуванням касир видає квитанцію, а потім іде фіксувати переказ. `scope="function"` каже: «спершу зафіксуй, потім видай квитанцію». У коді кроку це один рядок:

```python title="news_hub/api.py (фрагмент)"
# scope="function": COMMIT у get_db виконується ДО відправлення відповіді. Без цього (FastAPI ≥ 0.118)
# код після yield іде вже після відповіді — клієнт отримав би 200, навіть якщо COMMIT не вдався.
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]
```

`SessionDep` — це тип, який просять усі репозиторії. Тому правило діє для кожного ендпоінта, що працює з базою.

Як перевірити, що COMMIT справді стається до відповіді? У звичайній роботі COMMIT вдається, і різниці не видно. Треба зламати COMMIT навмисно. Тест закріплює це правило: він підміняє `get_db` версією, де замість COMMIT — виняток:

```python title="tests/test_crud.py (фрагмент)"
def test_failed_commit_is_500_not_200(client: TestClient) -> None:
    """COMMIT у get_db має статися ДО відповіді: якщо він падає — клієнт бачить помилку, а не «201 Created»."""
    working_db = app.dependency_overrides[get_db]

    async def broken_commit_db() -> AsyncIterator[AsyncSession]:
        async for session in working_db():
            yield session
            raise RuntimeError("COMMIT не вдався")    # як обрив з'єднання з базою під час COMMIT

    app.dependency_overrides[get_db] = broken_commit_db
    quiet = TestClient(app, raise_server_exceptions=False)
    assert quiet.post("/api/news", json=NEW).status_code == 500
    app.dependency_overrides[get_db] = working_db
```

- `working_db` — справжня (тестова) залежність, яку ми потім повернемо на місце.
- `broken_commit_db` віддає ту саму сесію, а після `yield` кидає виняток — так, ніби COMMIT упав.
- `raise_server_exceptions=False` — `TestClient` не прокидає виняток сервера в тест, а повертає відповідь, яку отримав би клієнт.
- `assert ... == 500` — клієнт має побачити помилку, а не успіх.

## Результат: що буде без `scope="function"` { #result }

??? question "Подумай: прибери `scope="function"` і запусти цей тест. Який код відповіді отримає клієнт?"
    У копії кроку замінили `Depends(get_db, scope="function")` на `Depends(get_db)` і запустили тести (FastAPI 0.166.0):

    ```text
    >       assert quiet.post("/api/news", json=NEW).status_code == 500
    E       AssertionError: assert 201 == 500
    E        +  where 201 = <Response [201 Created]>.status_code

    FAILED tests/test_crud.py::test_failed_commit_is_500_not_200 - AssertionError...
    1 failed, 31 passed
    ```

Клієнт отримав `201 Created`, хоча «COMMIT не вдався». Решта 31 тест пройшла: у звичайній роботі COMMIT вдається, і різниці не видно. Саме тому таку помилку потрібно закріплювати окремим тестом.

### Тестова база: та сама залежність, інша база { #test-db }

У тестах ми не хочемо чіпати справжню базу. `tests/conftest.py` підміняє `get_db` так само, як у кроці 2 підмінявся скрапер:

```python title="tests/conftest.py (фрагмент)"
TEST_DATABASE_URL = os.getenv("TEST_DATABASE_URL", "sqlite+aiosqlite://")


@pytest.fixture
def client() -> Iterator[TestClient]:
    # SQLite у пам'яті живе, поки відкрите з'єднання → StaticPool: одне з'єднання на весь тест
    extra = {"poolclass": StaticPool} if TEST_DATABASE_URL.startswith("sqlite") else {}
    engine = make_engine(TEST_DATABASE_URL, **extra)
    factory = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)

    async def create_tables() -> None:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    async def test_db() -> AsyncIterator[AsyncSession]:       # той самий контракт, що get_db
        ...

    app.dependency_overrides[get_db] = test_db
    app.dependency_overrides[get_scrapers] = lambda: {"async": fake_scraper, "sequential": fake_scraper}
    with TestClient(app) as c:
        c.portal.call(create_tables)            # у циклі подій застосунку, де працюватиме engine
        yield c
        c.portal.call(engine.dispose)
    app.dependency_overrides.clear()
```

??? question "Подумай: база `sqlite+aiosqlite://` живе в пам'яті. Що з нею станеться, якщо пул закриє з'єднання між двома запитами тесту?"
    Вона зникне разом з усіма таблицями: SQLite у пам'яті існує, поки відкрите його з'єднання. Наступний запит отримав би нове з'єднання і порожню базу без таблиці `news`. Тому для SQLite фікстура бере `StaticPool` — пул з одним з'єднанням на весь тест.

Що робить фікстура, по пунктах:

- **Окремий engine і порожні таблиці на кожен тест** — тести не бачать даних один одного.
- **Таблиці — з `Base.metadata.create_all`**, без Alembic: швидко, і схема та сама, що в `tables.py`.
- **`StaticPool`** — SQLite у пам'яті існує, поки відкрите його з'єднання. Пул з одним з'єднанням тримає базу живою на весь тест.
- **`c.portal.call(...)`** — async engine прив'язаний до циклу подій. `TestClient` запускає застосунок у своєму циклі, тому таблиці створюємо там само.
- **Ключ підміни — `get_db`**, хоча ендпоінти просять `SessionDep` з `scope="function"`: `dependency_overrides` шукає саму функцію-залежність.

## Пастка: «тести зелені, а клієнт бачить успіх без даних» { #pitfall }

Ти оновив FastAPI до свіжої версії. Усі тести, крім одного, зелені. Колега пропонує видалити «дивний» тест `test_failed_commit_is_500_not_200`, бо «він перевіряє неможливу ситуацію».

??? question "Подумай: що ти втратиш разом з цим тестом?"
    Єдиний захист від того, що COMMIT переїде на після відповіді. Решта тестів перевіряє лише випадки, де COMMIT вдається, — а там різниці не видно (`1 failed, 31 passed` вище). Без тесту наступна зміна `SessionDep` тихо поверне `201` для незбережених даних.

    **Правило:** поведінку, яка проявляється лише під час збою, закріплюй окремим тестом, що цей збій імітує.

## Підсумок і правило { #rule }

1. Транзакція — група змін, яка проходить цілком або ніяк. Один HTTP-запит — одна сесія й одна транзакція.
2. `get_db` — залежність з `yield`: до `yield` відкриває сесію, після — COMMIT або ROLLBACK, у кінці закриває. Усі залежності запиту отримують ту саму сесію.
3. `add` лише запам'ятовує об'єкт, `flush` відправляє SQL у відкриту транзакцію, `commit` робить її остаточною.
4. З FastAPI 0.118 код після `yield` за замовчуванням іде після відповіді. `scope="function"` повертає COMMIT на місце — до відповіді.

!!! tip "Правило"
    Одна сесія — одна транзакція — один запит. Відкривай і закривай її в залежності з `yield`, COMMIT роби до відповіді (`scope="function"`), а `flush()` — там, де ендпоінту потрібні `id` чи помилки обмежень бази вже зараз.

## Перевір себе { #questions }

1. Ендпоінт додав новину через `repo.create`, а потім кинув `HTTPException(400)`. Чи лишиться новина в базі?
2. Ти прибрав `flush()` з `add`. Що отримає клієнт на першому ж `POST /api/news` і чи збережеться новина?
3. Ендпоінт отримує `RepoDep` і `RowDep`. Скільки разів викличеться `get_db`?
4. Чому у фікстурі тестів підміняють `get_db`, а не `SessionDep`?

??? success "Відповіді"

    1. Ні. `flush` відправив `INSERT` у відкриту транзакцію, але виняток з ендпоінта потрапить у `except` у `get_db`, і той зробить ROLLBACK.
    2. `500`: у відповіді `id: None`, і `NewsOut` її не пропускає (`ResponseValidationError` вище). Новина не збережеться: виняток стається до COMMIT, і `get_db` робить ROLLBACK. Перевірили в копії кроку без `flush`: після такого `POST` запит `GET /api/news/count` повернув `{'count': 0}`. До `409` на дублікаті справа навіть не доходить.
    3. Один раз: результат залежності кешується в межах запиту.
    4. `dependency_overrides` шукає саму функцію-залежність; `SessionDep` — лише анотація, яка посилається на `get_db`.

## Довідка { #reference }

| Операція | Що робить | Коли SQL іде в базу |
|---|---|---|
| `session.add(obj)` | запам'ятовує об'єкт у сесії | ще ні |
| `await session.flush()` | `INSERT`/`UPDATE`/`DELETE` у межах відкритої транзакції; база дає `id`, `scraped_at`, перевіряє `UNIQUE` | зараз, але ще можна відкотити |
| `await session.commit()` | транзакція остаточна | зараз, назавжди |
| `await session.rollback()` | скасувати всі зміни транзакції | — |

| Налаштування | Значення в кроці | Що дає |
|---|---|---|
| `expire_on_commit=False` | `SessionFactory` | після `commit()` поля об'єкта доступні без нового `SELECT` |
| `autoflush=False` | `SessionFactory` | `flush` лише там, де його викликали явно (`add`, `delete`) |
| `Depends(get_db, scope="function")` | `SessionDep` | код після `yield` (COMMIT) — до відповіді; є з FastAPI 0.121 |
| `StaticPool` | `tests/conftest.py`, лише SQLite | одне з'єднання на тест, база в пам'яті не зникає |

**Далі:** [Annotated і Depends](endpoint_inputs.md). Сесія й транзакція на місці. Перш ніж писати CRUD, розберемо, як FastAPI готує аргументи ендпоінта: шлях, `Query`, тіло й ланцюжок залежностей до бази.

**Офіційна документація:** [Dependencies with yield](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/) — відкрити й закрити ресурс, `scope`; [SQLAlchemy: Asynchronous I/O](https://docs.sqlalchemy.org/en/21/orm/extensions/asyncio.html) — `AsyncSession`; [SQLAlchemy: Session Basics](https://docs.sqlalchemy.org/en/21/orm/session_basics.html) — `commit`, `rollback`, `flush`.
