---
title: "pytest-cov: як читати звіт покриття і гілок"
description: "Як читати звіт pytest-cov: непокриті рядки та гілки, налаштування .coveragerc, занижене покриття з async SQLAlchemy і помилка, яку знайшов звіт."
---

# pytest-cov: як читати звіт покриття і гілок

**Коротко.** Запусти `pytest --cov=пакет --cov-report=term-missing`: у колонці Missing будуть рядки, яких не виконав жоден тест. Увімкни `branch = true`, щоб бачити й пропущені гілки `if`. Якщо з async SQLAlchemy покриття занижене, додай у `.coveragerc` рядок `concurrency = thread,greenlet`.

> Крок 5 · розділ 6 з 7. Код: [`.coveragerc`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/.coveragerc), [`tests/integration/test_db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_db.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/models.py), [`tests/integration/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/test_api.py).
> Теорія: [Якість тестів: покриття, мутації, властивості](../../07_testing/quality.md); coverage.py — [branch coverage](https://coverage.readthedocs.io/en/latest/branch.html), [concurrency](https://coverage.readthedocs.io/en/latest/config.html#run-concurrency); [pytest-cov](https://pytest-cov.readthedocs.io/).
> Приклади до розділу: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`plain_branches.py`, `rbc_host.py`).

> **Що ти винесеш з цього розділу.** Ти навчишся читати звіт покриття: які рядки й **гілки** коду не виконав жоден тест. Ти побачиш, що звіт «з коробки» бреше для async SQLAlchemy, і виправиш це одним рядком `.coveragerc`. Головне — ти навчишся ставитися до червоного рядка не як до завдання «покрий», а як до питання «а що тут має статися?». Одне таке питання знайде третю помилку кроку: перевірка адрес пропускала `fakerbc.ua`.

## Задача { #task }

Три розділи — три знахідки: [модель відхиляла новини з `<time datetime>`](html_fixtures.md), [битий байт валив збір](fake_server.md), а [rate limit](async_client.md) тепер перевірено одночасними запитами. Щоразу помилку знаходив тест, який ми **здогадалися** написати.

А якщо не здогадалися? Чи є в `news_hub` код, якого не виконує жоден тест, — і ми про нього просто не знаємо?

??? question "Подумай: як дізнатися, які рядки коду виконались під час прогону тестів, не читаючи кожен тест?"
    Попросити Python записувати кожен виконаний рядок. У Python є гачок `sys.settrace`: функція, яку інтерпретатор викликає на кожному рядку коду. Записав номери рядків під час тестів — порівняв з усіма рядками файлу — отримав список невиконаних. Так і працює **coverage.py**: інструмент, який міряє **покриття** (англ. *coverage*) — частку коду, яку виконали тести.

## Ідея: сліди на снігу { #idea }

Уяви парк після снігопаду. Ти хочеш перевірити, чи охоронець обійшов усі доріжки. Питати його марно — він скаже «так». А сліди на снігу не брешуть: видно, якими доріжками ходили, а які лишились білими.

Але сліди мають пастку. Охоронець міг пройти **кожною** доріжкою — і жодного разу не звернути на розвилці праворуч. Усі доріжки затоптані, а поворот «праворуч від фонтана» — ні. Щоб це побачити, треба дивитися не лише на доріжки, а й на **переходи** між ними.

| Парк | Покриття |
|---|---|
| затоптана доріжка | рядок, який виконав хоч один тест |
| біла доріжка | непокритий рядок — його не виконав жоден тест |
| поворот на розвилці, яким не ходили | непокрита **гілка**: `if` завжди йшов в один бік |
| біла доріжка — привід піти й подивитися | червоний рядок — питання «що тут має статися?» |

## Спершу — простий Python { #plain-python }

Напишемо свій міні-coverage на `sys.settrace` і перевіримо ним спрощену копію валідатора з `ScrapeRequest` кроку 4. Він пропускає лише адреси rbc.ua і відхиляє решту (`examples/testing/step05/plain_branches.py`):

```python
def only_rbc(hosts: list[str]) -> list[str]:
    for host in hosts:
        if not host.endswith("rbc.ua"):
            raise ValueError(host)
    return hosts
```

Трасувальник записує виконані рядки (номери від `for` = 1) і **переходи** між ними. «Тест» 1 перевіряє відмову: `only_rbc(["evil.com"])`. «Тест» 2 — порожній список: `only_rbc([])`.

```text
== тест 1: only_rbc(['evil.com'])
  ✓ рядок 1: for host in hosts:
  ✓ рядок 2: if not host.endswith(...):
  ✓ рядок 3: raise ValueError(host)
  ✗ рядок 4: return hosts
  рядків: 3 з 4;  перехід 2 → 1 («адреса пройшла, беремо наступну»): НЕ БУВ
== тести 1 + 2: ще й only_rbc([])
  ✓ рядок 1: for host in hosts:
  ✓ рядок 2: if not host.endswith(...):
  ✓ рядок 3: raise ValueError(host)
  ✓ рядок 4: return hosts
  рядків: 4 з 4;  перехід 2 → 1 («адреса пройшла, беремо наступну»): НЕ БУВ
```

??? question "Подумай: після двох «тестів» покрито 4 з 4 рядків — 100%. Що в цій функції досі не перевірено жодного разу?"
    **Жодна адреса не пройшла перевірку.** Перехід 2 → 1 означає «`if` не спрацював, адреса — rbc.ua, беремо наступну». Він не стався ні разу: тест 1 одразу відмовив, тест 2 не мав адрес взагалі. Тобто ми ніколи не перевіряли, **які** адреси функція пропускає. А саме тут ховається питання: чи справді `endswith("rbc.ua")` пропускає лише rbc.ua?

    100% рядків — і повністю неперевірена половина логіки. Тому рахувати треба не лише рядки, а й гілки.

Свій трасувальник показав ідею, але для справжнього проєкту він не годиться: він дивиться на одну функцію, не вміє в звіти, не бачить потоків і greenlet, гальмує кожен рядок Python-викликом. Усе це вміє coverage.py, а pytest-cov під'єднує його до pytest одним прапорцем `--cov`.

## Звіт «з коробки» { #default-report }

Скільки коду виконують тести кроку 4? Стандартний звіт `pytest-cov` (з папки `steps/04_middleware_redis`, `pip install pytest-cov`):

```text
$ pytest -q -p no:cacheprovider --cov=news_hub --cov-report=term:skip-covered tests
Name                     Stmts   Miss  Cover
--------------------------------------------
news_hub/api.py            197     15    92%
news_hub/cache.py           60      1    98%
news_hub/db.py              26      8    69%
news_hub/jobs.py            58      1    98%
news_hub/parser.py          82     10    88%
news_hub/repository.py      58      6    90%
news_hub/scraper.py         49     28    43%
news_hub/tables.py          16      1    94%
--------------------------------------------
TOTAL                      670     70    90%

4 files skipped due to complete coverage.
47 passed in 1.82s
```

| Стовпчик | Що означає |
|---|---|
| `Stmts` | скільки рядків-інструкцій у файлі (порожні рядки й коментарі не рахуються) |
| `Miss` | скільки з них не виконав жоден тест |
| `Cover` | `(Stmts − Miss) / Stmts` |
| `term:skip-covered` | не показувати файли зі 100% |

90% виглядає непогано. Але ця цифра неточна, і за нею не видно, **які** рядки не виконувались.

## Зміна 1: `.coveragerc` { #coveragerc }

Налаштування coverage.py живуть у файлі `.coveragerc` у папці кроку:

```ini title=".coveragerc"
# Крок 5: pytest --cov=news_hub --cov-report=term-missing
[run]
source = news_hub
branch = true
# Без greenlet coverage не бачить рядків, які async SQLAlchemy виконує в greenlet
# (сесія, flush, commit) — і показує занижене покриття.
concurrency = thread,greenlet

[report]
show_missing = true
skip_covered = false
exclude_also =
    if TYPE_CHECKING:
```

| Рядок | Що змінює |
|---|---|
| `source = news_hub` | міряти лише код застосунку, не тести й не бібліотеки |
| `concurrency = thread,greenlet` | async SQLAlchemy виконує роботу з базою в greenlet ([крок 3](../03_sqlalchemy_alembic/index.md)); за замовчуванням coverage стежить лише за потоками і цих рядків не бачить |
| `branch = true` | рахує ще й **гілки**: чи виконувались обидва виходи кожного `if` і `for` — те, що наш трасувальник називав переходами |
| `show_missing = true` | стовпчик `Missing`: номери непокритих рядків і гілок (`197->196`) |
| `exclude_also = if TYPE_CHECKING:` | блок лише для mypy не рахується непокритим |

**Greenlet** — «легкий потік» з однойменного пакета. Async SQLAlchemy під капотом виконує синхронний код роботи з базою всередині greenlet, щоб його можна було викликати з `await`. Трасувальник coverage прив'язаний до потоку і перемикання між greenlet не помічає — рядки, виконані там, лишаються «білими», хоча по них ходили.

??? question "Подумай: як зміниться кількість непокритих рядків, якщо ввімкнути лише `concurrency = thread,greenlet`? Збільшиться, зменшиться, лишиться?"
    Зменшиться: ці рядки виконувались і раніше, звіт їх просто не бачив. pytest-cov знаходить `.coveragerc` у папці запуску сам, а чужий файл можна вказати через `--cov-config`. Ті самі тести кроку 4 з налаштуваннями кроку 5:

    ```text
    $ pytest -q -p no:cacheprovider --cov=news_hub --cov-config=../05_api_testing/.coveragerc --cov-report=term:skip-covered tests
    Name                     Stmts   Miss Branch BrPart  Cover   Missing
    --------------------------------------------------------------------
    news_hub/api.py            197      3     20      2    98%   124, 137, 197->196, 199
    news_hub/cache.py           60      1      6      1    97%   38
    news_hub/db.py              26      8      2      1    68%   26, 54-60
    news_hub/parser.py          82     10     32     10    82%   59, 79, 83, 87, 90, 101, 120, 123, 128, 132
    news_hub/repository.py      58      3     10      3    91%   57, 71, 73
    news_hub/scraper.py         49     28      6      0    38%   50-61, 65-72, 78-81, 86-89
    news_hub/tables.py          16      1      0      0    94%   28
    --------------------------------------------------------------------
    TOTAL                      670     54     92     17    90%

    5 files skipped due to complete coverage.
    47 passed in 2.33s
    ```

Що змінилось — по налаштуваннях окремо:

| Налаштування | Непокритих рядків | Загалом |
|---|---|---|
| за замовчуванням | 70 | 90% |
| лише `concurrency = thread,greenlet` | 54 | 92% |
| `greenlet` + `branch = true` | 54 | 90% |

Непокритих рядків стало 54 замість 70: ці 16 рядків виконувались і раніше, звіт їх просто не бачив (у `api.py` 15 → 3, у `repository.py` 6 → 3). Загальна цифра потім знову знижується до 90%, бо тепер рахуються ще й гілки: 17 з 92 пройдено лише в один бік.

Нові стовпчики:

| Стовпчик | Що означає |
|---|---|
| `Branch` | скільки гілок (виходів з `if`, `for`, `while`) у файлі |
| `BrPart` | скільки з них пройдено лише частково — в один бік |
| `197->196` у `Missing` | перехід з рядка 197 на рядок 196, якого не було жодного разу |

??? question "Подумай: в `api.py` кроку 4 рядок 196 — `for url in pages or []:`, 197 — `if not (url.host or "").endswith("rbc.ua"):`, 199 — `return pages`. Що означає `197->196, 199`? Порівняй з простим Python."
    Це той самий валідатор `ScrapeRequest.only_rbc`, що в нашому трасувальнику, і та сама картина. Перехід 197 → 196 — «адреса пройшла перевірку, беремо наступну» — не стався жодного разу, а `return pages` не виконався зовсім. Тобто валідатор у тестах тільки **відхиляв**: правильного списку `pages` не передавав ніхто. (Без `pages` у тілі валідатор не викликається взагалі: Pydantic не перевіряє значення за замовчуванням.)

    Звіт не каже, що тут помилка. Він каже: **«ніхто не перевіряв, що сюди проходить»**. Тримай це питання — до нього ми повернемося в [третій знахідці](#fakerbc).

## Зміна 2: червоні рядки → питання → тести { #red-lines }

Найлегше — подивитися на `Missing` і написати тести, які «зафарбують» ці рядки. Це помилка.

??? question "Подумай: чому тест, написаний «щоб покрити рядок 199», може бути гіршим, ніж його відсутність?"
    Бо його легко написати так, що він **виконує** рядок, але нічого не **перевіряє**: викликав `only_rbc(["https://www.rbc.ua/"])`, рядок 199 зелений, `assert` немає. Покриття росте, а впевненості — ні. Ще гірше: зелений рядок у звіті тепер каже «тут усе перевірено», і наступна людина туди не подивиться.

    Покриття показує, куди тести **не ходили**. Воно не каже, чи перевіряли вони щось там, куди ходили.

Тому червоний рядок — не завдання «покрий», а питання «а що тут має статися?». П'ять таких питань стали тестами кроку 5:

| Непокрите (крок 4) | Питання | Новий тест | Знайшов |
|---|---|---|---|
| `scraper.py` 38%: `fetch_one`, `scrape_*` | що буде при 403, тайм-ауті, битій сторінці? | `unit/test_scraper.py` ([мок](mock_network.md)), `integration/test_scraper_server.py` ([фейк](fake_server.md)) | битий байт валить увесь збір |
| `db.py` 54–60: справжній `get_db`; 26: гілка PostgreSQL | чи робить справжній `get_db` commit і rollback? | `integration/test_db.py` | — (працює; тепер це доведено) |
| `api.py` 124, 137: тіла `get_scrapers`, `get_session_factory` | що вони повертають без підміни? | `test_real_dependencies_point_at_real_objects` | — |
| `api.py` 197→196, 199: правильний список `pages` | що буде з правильним списком? з адресою, схожою на rbc.ua? | `test_custom_pages_reach_scraper_as_strings`, `test_is_rbc_host` | `fakerbc.ua` проходить перевірку |
| `repository.py` 71, 73: фільтри `category`, `source` | чи працюють фільтри разом? | `test_filters_combine` | — |
| `parser.py`: гілки `continue` | що парсер пропускає? | `test_what_parser_skips` | — |

Шлях від червоного рядка до знахідки:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. звіт"]
        direction LR
        A1["api.py Missing:<br>197->196, 199"]
    end
    subgraph S2 ["2. питання"]
        direction LR
        B1["що буде з правильним<br>списком pages?"] ~~~ B2["що буде з адресою,<br>схожою на rbc.ua?"]
    end
    subgraph S3 ["3. тест"]
        direction LR
        C1["test_custom_pages_<br>reach_scraper_as_strings"] ~~~ C2["test_is_rbc_host<br>межові значення"]
    end
    subgraph S4 ["4. результат"]
        direction LR
        D1["рядки покриті"] ~~~ D2["fakerbc.ua проходить:<br>помилка в коді"]
    end
    S1 --> S2 --> S3 --> S4

    class A1 warning
    class B1,B2 decision
    class C1,C2 step
    class D1 success
    class D2 error
```

### Фільтри і власні `pages` { #api-tests }

```python title="tests/integration/test_api.py (фрагменти)"
@pytest.mark.parametrize(("params", "expected"), [
    ({"source": "auto.rbc.ua"}, 1),
    ({"category": "Новини", "source": "rbc.ua"}, 167),
    ({"category": "Спорт"}, 0),
    ({"source": "auto.rbc.ua", "lang": "uk"}, 0),                  # фільтри поєднуються через AND
])
def test_filters_combine(client: TestClient, params: dict[str, str], expected: int) -> None:
    """Крок 5: фільтри category і source не перевіряв жоден тест (покриття: repository.py, рядки 71, 73)."""
    client.post("/api/scrape", json={"source": "snapshot"})
    assert len(client.get("/api/news", params={**params, "limit": 1000}).json()) == expected


def test_custom_pages_reach_scraper_as_strings(client: TestClient) -> None:
    """Непокрита гілка (coverage): правильний список pages — дійшов до скрапера рядками, а не HttpUrl."""
    received: list[list[str] | None] = []

    async def spy(pages: list[str] | None) -> ScrapeOutcome:
        received.append(pages)
        return ScrapeOutcome(pages=[], news=[], total_time=0.0)

    app.dependency_overrides[get_scrapers] = lambda: {"async": spy, "sequential": spy}
    pages = ["https://www.rbc.ua/ukr/news/", "https://auto.rbc.ua/"]
    assert client.post("/api/scrape", json={"pages": pages}).status_code == 200
    assert received == [pages]
```

`spy` — «шпигун»: заглушка, яка запам'ятовує, з чим її викликали. Тест перевіряє не лише `200`, а й **що** дійшло до скрапера: рядки, а не об'єкти `HttpUrl`. Це і є відповідь на питання «що тут має статися?» — а не просто «зафарбувати рядок 199».

### Справжній `get_db` { #real-get-db }

API-тести підміняють `get_db` копією з `conftest.py` (`TestDatabase.get_db`), тож оригінал не виконується ніколи (`db.py` 54–60).

??? question "Подумай: копія і оригінал однакові. Навіщо тестувати оригінал, якщо копія перевірена 47 інтеграційними тестами?"
    Бо «однакові» — лише сьогодні. Завтра хтось змінить оригінал — скажімо, загубить `rollback()` у гілці `except` — і забуде про копію. Усі 47 тестів лишаться зеленими: вони ходять через копію. А на сервері невдалий запит залишатиме сесію в зламаному стані. Тест, що виконує **саме** код, який працює на сервері, — єдиний спосіб це помітити.

`test_db.py` викликає **оригінал** так, як це робить FastAPI, а патчить лише фабрику сесій, яку `get_db` шукає в модулі `db`:

```python title="tests/integration/test_db.py (фрагменти)"
@pytest_asyncio.fixture
async def factory(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = db.make_engine("sqlite+aiosqlite://", poolclass=StaticPool)
    async with engine.begin() as conn:
        await conn.run_sync(db.Base.metadata.create_all)
    test_factory = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(db, "SessionFactory", test_factory)      # patch where used
    yield test_factory
    await engine.dispose()


@pytest.mark.asyncio
async def test_success_commits(factory: async_sessionmaker[AsyncSession]) -> None:
    dependency = db.get_db()                       # так його викликає FastAPI: до yield …
    session = await anext(dependency)
    session.add(row(1))
    with pytest.raises(StopAsyncIteration):        # … і після відповіді ендпоінта — код після yield
        await anext(dependency)
    assert await count(factory) == 1


@pytest.mark.asyncio
async def test_exception_rolls_back_and_propagates(factory: async_sessionmaker[AsyncSession]) -> None:
    dependency = db.get_db()
    session = await anext(dependency)
    session.add(row(1))
    await session.flush()                          # INSERT уже в базі, але в незавершеній транзакції
    with pytest.raises(RuntimeError, match="ендпоінт упав"):
        await dependency.athrow(RuntimeError("ендпоінт упав"))    # так FastAPI передає виняток у залежність
    assert await count(factory) == 0
```

`get_db` — асинхронний генератор: код до `yield` відкриває сесію, після — робить `commit` або `rollback`. FastAPI проходить його в два кроки, і тест робить те саме вручну:

| Що робить FastAPI | Що робить тест |
|---|---|
| перед ендпоінтом: взяти значення з генератора | `await anext(dependency)` → сесія |
| ендпоінт відпрацював успішно: продовжити генератор | ще раз `anext` → код після `yield` (`commit`) → `StopAsyncIteration` |
| ендпоінт упав: кинути виняток у генератор | `dependency.athrow(RuntimeError(...))` → `except` → `rollback` → `raise` |

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. anext(dependency): код до yield"]
        direction LR
        A1["SessionFactory()<br>тестова, з monkeypatch"] --> A2["yield session"]
    end
    subgraph S2 ["2. «ендпоінт»"]
        direction LR
        B1["session.add(row(1))<br>flush → INSERT"]
    end
    subgraph S3 ["3а. успіх: anext ще раз"]
        direction LR
        C1["commit()"] --> C2["StopAsyncIteration<br>у базі 1 рядок"]
    end
    subgraph S4 ["3б. виняток: athrow"]
        direction LR
        D1["except Exception"] --> D2["rollback()"] --> D3["raise<br>у базі 0 рядків"]
    end
    S1 --> S2
    S2 --> S3
    S2 --> S4

    class A1,A2,B1 step
    class C1 decision
    class C2 success
    class D1 warning
    class D2,D3 error
```

Ще два тести без бази взагалі: `make_engine` з адресою PostgreSQL створює engine з `pool_size=10` (з'єднання не відкривається, сервер не потрібен — це покриває гілку `db.py:26`), а `get_session_factory()` і `get_scrapers()` без підміни повертають справжні об'єкти (`api.py` 124, 137). Те, що тести завжди підміняють, хоч раз виконується без підміни.

### Третя знахідка: `fakerbc.ua` { #fakerbc }

Повернімося до гілки `197->196`. Жоден тест не передавав **правильний** список `pages`, тож ніхто не питав, які адреси валідатор пропускає. Перевіримо межові значення — те, що має пройти, і те, що «майже» rbc.ua.

??? question "Подумай: `"fakerbc.ua".endswith("rbc.ua")` — `True` чи `False`? А `"rbc.ua.evil.com"`?"
    `"fakerbc.ua".endswith("rbc.ua")` — **`True`**: рядок справді закінчується на `rbc.ua`. `endswith` не знає, що таке домен, він порівнює символи. `"rbc.ua.evil.com"` — `False`. Порівняння зі справжньою перевіркою доменів (`examples/testing/step05/rbc_host.py`):

    ```python
    from news_hub.models import is_rbc_host

    for host in ("rbc.ua", "www.rbc.ua", "auto.rbc.ua", "fakerbc.ua", "rbc.ua.evil.com"):
        print(f"{host:16} endswith('rbc.ua'): {host.endswith('rbc.ua')!s:5}  is_rbc_host: {is_rbc_host(host)}")
    ```

    ```text
    rbc.ua           endswith('rbc.ua'): True   is_rbc_host: True
    www.rbc.ua       endswith('rbc.ua'): True   is_rbc_host: True
    auto.rbc.ua      endswith('rbc.ua'): True   is_rbc_host: True
    fakerbc.ua       endswith('rbc.ua'): True   is_rbc_host: False
    rbc.ua.evil.com  endswith('rbc.ua'): False  is_rbc_host: False
    ```

Отже, `POST /api/scrape` з `{"pages": ["https://fakerbc.ua/"]}` змушував сервер завантажити чужий сайт на прохання будь-кого. Це вразливість **SSRF** (англ. *server-side request forgery*, «підробка запиту від сервера»): сервер ходить туди, куди скаже нападник, — з власної мережі й від власного імені. Детально — у [кроці 8](../08_security/index.md). І ту саму адресу пропускала модель `NewsItem`: у ній була така сама перевірка.

Правильно — домен або дорівнює `rbc.ua`, або закінчується на `.rbc.ua` (з крапкою). І одна функція для обох місць, щоб перевірки не розійшлися:

```diff title="news_hub/models.py і news_hub/api.py"
+def is_rbc_host(host: str | None) -> bool:
+    """rbc.ua або його піддомен (www., auto.). Не endswith("rbc.ua"): тоді пройшов би і fakerbc.ua."""
+    return host == "rbc.ua" or (host or "").endswith(".rbc.ua")
 ...
-        if not (url.host or "").endswith("rbc.ua"):
+        if not is_rbc_host(url.host):
```

```python title="tests/unit/test_models.py (фрагмент)"
@pytest.mark.parametrize(("host", "allowed"), [
    ("rbc.ua", True), ("www.rbc.ua", True), ("auto.rbc.ua", True),
    ("fakerbc.ua", False), ("rbc.ua.evil.com", False), ("", False), (None, False),
])
def test_is_rbc_host(host: str | None, allowed: bool) -> None:
    """Межові значення: і те, що має пройти, і те, що «майже» rbc.ua."""
    assert is_rbc_host(host) is allowed
```

На коді кроку 4 новий випадок у `test_bad_input_is_422` падає — сервер прийняв `fakerbc.ua`:

```text
E       assert 200 == 422
FAILED tests/integration/test_api.py::test_bad_input_is_422[post-/api/scrape-kwargs4-pages]
```

Зверни увагу: звіт покриття не знайшов цю помилку сам. Він показав місце, куди не ходив жоден тест. Помилку знайшло **питання**, яке ми поставили до цього місця.

## Результат { #result }

```text
$ pytest -q -p no:cacheprovider --cov=news_hub --cov-report=term:skip-covered
Name                 Stmts   Miss Branch BrPart  Cover   Missing
----------------------------------------------------------------
news_hub/cache.py       60      1      6      1    97%   38
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
----------------------------------------------------------------
TOTAL                  681      3     94      2    99%

9 files skipped due to complete coverage.
92 passed in 4.89s
```

Покриття збільшує час прогону (тут 2.96 с без нього → 4.89 с з ним): трасувальник працює на кожному рядку. Тож у щоденній роботі `--cov` не обов'язковий — його вмикають перед комітом і в CI.

Лишились три рядки, і їх свідомо не покрито:

| Рядок | Що там | Чому не покрито |
|---|---|---|
| `cache.py:38` | `Redis.from_url(...)` — справжній Redis | у звичайному прогоні Redis — fakeredis; рядок покриває прогін з `TEST_REDIS_URL` |
| `parser.py:123` | `if not isinstance(a, Tag): continue` | перевірка типу для mypy: `find_all("a", href=True)` дає лише `Tag` |
| `tables.py:28` | `NewsRow.__repr__` | лише для налагодження |

??? question "Подумай: чи варто дописати тест, який покриє `parser.py:123`, щоб отримати круглі 100%?"
    Ні. Щоб виконати цей рядок, тест мав би підсунути `find_all` щось, що не є `Tag`, — а справжній beautifulsoup4 такого не повертає. Тобто тест перевіряв би ситуацію, якої не буває, і заради цього мокав би бібліотеку. Рядок існує для mypy: він звужує тип. 100% — не мета. Мета — щоб кожен непокритий рядок був **рішенням з причиною**, як у таблиці вище, а не випадком.

З `TEST_DATABASE_URL` і `TEST_REDIS_URL` (PostgreSQL 16, Redis 7) картина дзеркальна: `cache.py:38` покрито, а непокритими стають 36–37 — гілка fakeredis:

```text
news_hub/cache.py       60      2      6      1    95%   36-37
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
TOTAL                  681      4     94      2    99%
92 passed in 8.36s
```

Два прогони можна скласти в один звіт: другий запуск з `--cov-append` додає дані до `.coverage` першого:

```text
$ pytest -q --cov=news_hub --cov-report=
$ TEST_REDIS_URL=redis://localhost:6379/15 pytest -q --cov=news_hub --cov-append --cov-report=term:skip-covered
news_hub/parser.py      82      1     32      1    98%   123
news_hub/tables.py      16      1      0      0    94%   28
TOTAL                  681      2     94      1    99%
10 files skipped due to complete coverage.
```

Файл `.coverage` з'являється в папці запуску; у git він не потрапляє (`.gitignore`). HTML-звіт, де кожен рядок підсвічено зеленим, червоним чи жовтим (частково пройдена гілка), — `pytest --cov=news_hub --cov-report=html` → `htmlcov/index.html`.

## Правило { #rule }

!!! tip "Правило"
    Для async SQLAlchemy вмикай `concurrency = thread,greenlet`, інакше звіт занижений; рахуй гілки (`branch = true`). Кожен червоний рядок — питання «що тут має статися?», а відповідь — тест з `assert`, а не просто виконаний рядок. 100% — не мета: мета, щоб кожен непокритий рядок був рішенням, а не випадком.

## Підсумок { #summary }

1. **Покриття — сліди тестів у коді:** coverage.py записує виконані рядки через трасування, pytest-cov вмикає його прапорцем `--cov`.
2. **Звіт «з коробки» для async SQLAlchemy занижений:** рядки в greenlet не видно. Лікується `concurrency = thread,greenlet`.
3. **Рядків мало — потрібні гілки:** 100% рядків буває при неперевіреній половині логіки. `branch = true` показує переходи, яких не було (`197->196`).
4. **Червоний рядок — питання, а не завдання.** Питання до гілки валідатора знайшло третю помилку: `endswith("rbc.ua")` пропускав `fakerbc.ua` (SSRF). Виправлення — `is_rbc_host`.
5. **Справжній `get_db` теж треба виконати:** тести через копію не помітять, якщо оригінал зламається.

## Перевір себе { #check }

1. Що змінює `concurrency = thread,greenlet` у звіті покриття і чому це стосується саме async SQLAlchemy?
2. Функція покрита на 100% рядків. Чи означає це, що всі її гілки перевірено? Наведи приклад з цього розділу.
3. Що означає `197->196` у стовпчику `Missing`?
4. Чому `endswith(".rbc.ua")` з крапкою правильний, а без крапки — ні?
5. Навіщо тестувати справжній `get_db`, якщо API-тести працюють?
6. Чому `parser.py:123` не покрито, і чи треба це виправляти?

??? success "Відповіді"

    1. coverage починає бачити рядки, виконані в greenlet, — у них async SQLAlchemy працює з базою. Без цього звіт занижений: на тестах кроку 4 — 70 непокритих рядків замість 54.
    2. Ні. `only_rbc` у простому Python після двох «тестів» мав 4 з 4 рядків, але перехід «адреса пройшла, беремо наступну» не стався жодного разу — і саме там ховалась помилка з `fakerbc.ua`.
    3. Перехід з рядка 197 на рядок 196, якого не було жодного разу: `if` на рядку 197 жодного разу не пішов у бік «умова хибна, повертаємося до `for`».
    4. З крапкою перевіряється межа домену: `auto.rbc.ua` закінчується на `.rbc.ua`, а `fakerbc.ua` — ні. Без крапки `endswith` порівнює символи і пропускає будь-який домен, що закінчується буквами `rbc.ua`.
    5. API-тести підміняють `get_db` копією з `conftest.py`, тож оригінал не виконується ніколи. Копія може розійтися з оригіналом (наприклад, загубити `rollback`), а тести лишаться зеленими.
    6. Це `if not isinstance(a, Tag): continue` — перевірка для mypy: `find_all("a", href=True)` повертає лише `Tag`, тож на справжніх даних гілка не виконується. Виправляти не треба: рядок непокритий свідомо, і причина відома.

**Далі:** [requirements.txt: як перевірити мінімальні версії бібліотек](min_versions.md) — що обіцяє `requirements.txt`. Покриття 99%, усі 92 тести зелені. Але зелені — на **твоїх** версіях бібліотек. А `requirements.txt` обіцяє, що проєкт працює й на старіших. Хтось це перевіряв?

**Офіційна документація:** [coverage.py](https://coverage.readthedocs.io/en/latest/) — покриття рядків і гілок.
