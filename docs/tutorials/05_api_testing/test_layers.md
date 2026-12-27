---
title: "Юніт тести та інтеграційні тести: різниця в pytest"
description: "Чим юніт тести відрізняються від інтеграційних і як розділити їх у pytest: дві папки, свій conftest.py, автоматичні маркери і запуск pytest -m unit."
---

# Юніт тести та інтеграційні тести: різниця в pytest

**Коротко.** Юніт тест перевіряє одну функцію без бази, мережі й Redis, тому триває мілісекунди. Інтеграційний перевіряє кілька частин разом, наприклад API з базою. Поклади їх у папки `tests/unit/` і `tests/integration/`: швидкі запускай після кожної зміни командою `pytest -m unit`, усі – перед комітом.

> Крок 5 · розділ 1 з 7. Код: [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/conftest.py), [`pytest.ini`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/pytest.ini), [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/tests/integration/conftest.py).
> Теорія: [Частина VII. Тестування API](../../07_testing/README.md), [Основи pytest](../../07_testing/pytest_basics.md); [піраміда тестів](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/testing_foundations_full/) і [маркери pytest](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/pytest_basics_full/) у Django-книзі.

> **Що ти винесеш з цього розділу.** Ти розкладеш тести по двох папках: швидкі тести однієї функції — окремо, тести всього застосунку з базою й Redis — окремо. Ти побачиш, як pytest сам ставить кожному тесту мітку за назвою папки, і навчишся запускати лише швидкі тести однією командою `pytest -m unit`. А ще зрозумієш, чому unit-тест фізично не може випадково підняти базу.

## Задача { #task }

У кроці 4 тести лежать поруч, в одній папці:

```text
tests/
├── conftest.py          ← тестова база, Redis, TestClient
├── test_models.py
├── test_parser.py
├── test_api.py
├── test_crud.py
└── test_redis.py
```

Спільний `conftest.py` піднімає тестову базу й Redis. Щоб перевірити одну функцію парсера, pytest однаково збирає тести, які запускають застосунок, базу й Redis, і всім їм доступні фікстури бази.

Уяви, як ти працюєш над парсером. Змінив один рядок — хочеш дізнатися, чи нічого не зламав. Запускаєш `pytest` і чекаєш, поки пройдуть тести CRUD, кешу, rate limit — ті, що до парсера не мають жодного стосунку.

??? question "Подумай: ти змінюєш парсер двадцять разів за годину. Що станеться з твоєю звичкою запускати тести, якщо кожен прогін триває вдвічі-втричі довше, ніж треба?"
    Ти почнеш запускати їх рідше. Спершу «після кожних трьох змін», потім «перед комітом», потім «а, CI перевірить». А чим рідше запускаєш тести, тим більше змін між прогонами, і тим важче зрозуміти, яка саме зламала тест.

    Тести, які запускають рідко, ловлять помилки пізно. Тому швидкі перевірки мають бути **справді** швидкими і запускатися окремо.

Нам потрібні два режими:

- **після кожної зміни** — лише швидкі тести однієї функції чи класу, за секунду;
- **перед комітом і в CI** — усе, разом із застосунком, базою, Redis і HTTP.

**CI** (англ. *continuous integration*, «безперервна інтеграція») — сервер, який сам запускає всі тести на кожен push у репозиторій. Ми налаштуємо його в [кроці 12](../12_ci_cd/index.md).

## Ідея: дві полиці в майстерні { #idea }

Уяви майстерню з ремонту годинників. На верстаті під рукою — лупа й маленька викрутка: ними майстер перевіряє кожне коліщатко, щойно його поставив. Це секунди. А в кутку стоїть великий стенд: на ньому годинник цілу добу ходить у різних положеннях і при різній температурі. Туди годинник ставлять один раз, коли він уже зібраний.

Ніхто не тягне годинник на стенд після кожного коліщатка. І ніхто не віддає годинник клієнтові, перевіривши лише лупою.

| Майстерня | Тести News Hub |
|---|---|
| лупа на верстаті: одна деталь, секунди | **unit-тест** (англ. *unit* — «одиниця»): одна функція чи клас, без бази, Redis і мережі |
| стенд: весь годинник, довго | **integration-тест** («інтеграційний»): кілька частин разом — застосунок, база, Redis, HTTP |
| дві різні полиці для інструментів | дві папки: `tests/unit/` і `tests/integration/` |

Ідея розділу: **розкласти тести по полицях** так, щоб одна команда брала лише лупу, а інша — усе.

## Зміна 1: дві папки { #folders }

```text title="tests/: крок 4 → крок 5"
tests/                              tests/
├── conftest.py                     ├── conftest.py        ← фікстура html(), маркер за папкою
├── test_models.py                  ├── factories.py       ← make_raw(**зміни)
├── test_parser.py                  ├── fixtures/          ← збережені сторінки *.html
├── test_api.py                     ├── unit/              ← без бази, Redis і мережі
├── test_crud.py                    │   ├── test_parser.py, test_models.py
└── test_redis.py                   │   ├── test_pipeline.py    ← парсер → модель
                                    │   └── test_scraper.py     ← мережа під моком
                                    └── integration/       ← застосунок цілком
                                        ├── conftest.py    ← client, aclient, тестова база
                                        ├── test_api.py, test_crud.py, test_redis.py
                                        ├── test_async_api.py       ← httpx.AsyncClient
                                        ├── test_db.py              ← справжній get_db
                                        └── test_scraper_server.py  ← локальний HTTP-сервер
```

Прочитаймо дерево зліва направо:

- старі тести не зникли, а **переїхали**: `test_parser.py` і `test_models.py` — в `unit/`, `test_api.py`, `test_crud.py`, `test_redis.py` — в `integration/`;
- з'явилися нові файли (про кожен — свій розділ кроку): `factories.py`, `fixtures/`, `test_pipeline.py`, `test_scraper.py`, `test_async_api.py`, `test_db.py`, `test_scraper_server.py`;
- `conftest.py` тепер **два**: кореневий і в `integration/`.

Навіщо другий `conftest.py`? **`conftest.py`** — файл, з якого pytest бере фікстури. Він діє на свою папку і всі вкладені. Тому все про базу, Redis і `TestClient` переїхало в `tests/integration/conftest.py`: unit-тести цих фікстур не бачать і не можуть випадково підняти застосунок. У кореневому `tests/conftest.py` лишилось лише спільне: HTML-фікстури і маркери.

??? question "Подумай: що станеться, якщо в `tests/unit/` написати тест, який просить фікстуру `client`?"
    pytest не знайде її: `client` оголошено в `tests/integration/conftest.py`, а цей файл на папку `unit/` не діє. Запуск у копії кроку з тимчасовим тестом `tests/unit/test_tmp.py`:

    ```python
    def test_unit_wants_app(client) -> None:
        assert client.get("/health").status_code == 200
    ```

    ```text
    E       fixture 'client' not found
    1 error in 0.01s
    ```

    Це не незручність, а захист. Unit-тест, якому раптом знадобилась база, — сигнал, що він насправді інтеграційний і лежить не на тій полиці.

| Шар | Що перевіряє | Що справжнє | Приклади |
|---|---|---|---|
| unit | одну функцію чи клас | лише код, що тестується; мережа — мок | `test_parser.py`, `test_models.py`, `test_pipeline.py`, `test_scraper.py` |
| integration | кілька частин разом | застосунок, SQLite/PostgreSQL, fakeredis/Redis, aiohttp | `test_api.py`, `test_crud.py`, `test_db.py`, `test_scraper_server.py` |

**Мок** — підробка, яка прикидається справжнім об'єктом і відповідає так, як скаже тест. Детально — у розділі [Мок aiohttp](mock_network.md).

## Зміна 2: маркер ставить папка { #marker-hook }

Папки розкладають тести для людини. А як сказати pytest «запусти лише unit»? Для цього є **маркери** — мітки на тестах. `pytest -m unit` виконує лише тести з міткою `unit`.

Можна писати `@pytest.mark.unit` над кожним тестом. Але про нього легко забути, а тест без маркера тихо випаде з `pytest -m unit`.

??? question "Подумай: колега додав у `tests/unit/` новий тест і забув написати `@pytest.mark.unit`. Тест містить помилку. Коли її знайдуть?"
    Не після наступної зміни. `pytest -m unit` цього тесту не вибере: мітки немає, і pytest мовчки пропустить його, ніде не попередивши. Помилку знайде лише повний прогін — перед комітом або в CI. Тобто пізніше, ніж міг би.

    Правило, яке тримається на пам'яті людини, рано чи пізно порушать. Краще, щоб мітку ставив код.

Тому маркер ставить хук:

```python title="tests/conftest.py (фрагмент)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Маркер з назви папки: не треба пам'ятати про @pytest.mark.unit у кожному файлі."""
    for item in items:
        for layer in ("unit", "integration"):
            if f"{Path('tests') / layer}" in str(item.path):
                item.add_marker(getattr(pytest.mark, layer))
```

Прочитаймо рядок за рядком:

- `pytest_collection_modifyitems` — **хук** pytest. Хук — функція з особливим ім'ям: ти її не викликаєш, її викликає pytest сам. Цю — коли вже зібрав усі тести, але ще не запустив жодного.
- `items` — список усіх зібраних тестів. Кожен `item` знає свій файл: `item.path`.
- `for layer in ("unit", "integration")` — перевіряємо обидві полиці.
- `Path('tests') / layer` дає `tests/unit` на Linux і `tests\unit` на Windows, тому перевірка працює на обох системах.
- `getattr(pytest.mark, layer)` — те саме, що `pytest.mark.unit` чи `pytest.mark.integration`, лише ім'я береться зі змінної.
- `item.add_marker(...)` — приклеїти мітку до тесту.

Шлях одного тесту від збирання до запуску з `-m unit`:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. збирання: pytest знаходить тести"]
        direction LR
        C1["tests/unit/test_parser.py<br>test_containers_strategy"] ~~~ C2["tests/integration/test_api.py<br>test_health"]
    end
    subgraph S2 ["2. хук pytest_collection_modifyitems"]
        direction LR
        H1["'tests/unit' у шляху?"] -- так --> H2["add_marker(unit)"]
        H3["'tests/integration' у шляху?"] -- так --> H4["add_marker(integration)"]
    end
    subgraph S3 ["3. фільтр -m unit"]
        direction LR
        F1["test_containers_strategy<br>має unit"] ~~~ F2["test_health<br>немає unit"]
    end
    subgraph S4 ["4. запуск"]
        direction LR
        R1["виконано"] ~~~ R2["deselected"]
    end
    S1 --> S2 --> S3 --> S4

    class C1,C2 step
    class H1,H3 decision
    class H2,H4,F1 success
    class F2 warning
    class R1 success
    class R2 warning
```

Зверни увагу: блок `S2` не знає жодного тесту на ім'я. Він дивиться лише на шлях. Новий файл у `tests/unit/` отримає мітку сам.

## Зміна 3: маркери оголошено в `pytest.ini` { #pytest-ini }

Останній шматок — сказати pytest, що мітки `unit` і `integration` існують. Для цього є `pytest.ini`, файл налаштувань pytest у корені кроку:

```ini title="pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі
    integration: API разом з базою й Redis
asyncio_default_fixture_loop_scope = function
```

| Рядок | Що робить |
|---|---|
| `markers = …` | реєструє маркери; `pytest --markers` покаже їх з описом |
| `asyncio_default_fixture_loop_scope = function` | кожна async-фікстура (пакет `pytest-asyncio`) отримує свій цикл подій на тест — тести не ділять стан циклу |
| `pythonpath = .` | `from tests.factories import make_raw` працює з будь-якої папки запуску |

`testpaths = tests` — де шукати тести, якщо запустити просто `pytest`. **Цикл подій** — механізм `asyncio`, який по черзі виконує корутини; про нього — у [частині IV](../../04_async/README.md).

Що показує `pytest --markers` (перші рядки):

```text
@pytest.mark.unit: швидкі тести однієї функції чи класу — без бази, Redis і мережі

@pytest.mark.integration: API разом з базою й Redis
```

??? question "Подумай: хук уже ставить мітки. Що зміниться, якщо прибрати рядки `markers` з `pytest.ini`?"
    pytest не впаде, а попередить. Ось той самий прогін з видаленими рядками `markers`:

    ```text
    tests/conftest.py:19: PytestUnknownMarkWarning: Unknown pytest.mark.unit - is this a typo?  You can register custom marks to avoid this warning - for details, see https://docs.pytest.org/en/stable/how-to/mark.html
    tests/conftest.py:19: PytestUnknownMarkWarning: Unknown pytest.mark.integration - is this a typo?  ...
    39 passed, 53 deselected, 2 warnings in 0.73s
    ```

    pytest не знає, чи `unit` — задумана мітка, чи одруківка на кшталт `@pytest.mark.unti`. Реєстрація в `markers` знімає це питання і дає опис для `pytest --markers`.

А от одруківку в самій команді pytest не помітить:

```text
$ pytest -q -p no:cacheprovider -m unitt
92 deselected in 0.61s
```

Жодного тесту не виконано, і жодної помилки. Вираз після `-m` pytest не перевіряє: просто немає тестів з міткою `unitt`. Тому дивись на підсумковий рядок: якщо в ньому немає `passed`, щось не так з командою.

## Результат { #result }

```text
$ pytest -q -p no:cacheprovider -m unit
.......................................                                  [100%]
39 passed, 53 deselected in 0.74s
$ pytest -q -p no:cacheprovider -m integration
.....................................................                    [100%]
53 passed, 39 deselected in 3.24s
$ pytest -q -p no:cacheprovider
........................................................................ [ 78%]
....................                                                     [100%]
92 passed in 3.08s
```

**deselected** — «не вибрано»: тести, які pytest зібрав, але пропустив через фільтр `-m`.

Час залежить від машини: повторний запуск дав `92 passed in 3.15s` і `39 passed, 53 deselected in 0.70s`. Співвідношення лишається: unit — секунда, integration — у кілька разів довше, бо кожен тест піднімає застосунок, базу і Redis.

| Файл | Тестів | Шар |
|---|---|---|
| `unit/test_models.py` | 22 | unit |
| `unit/test_parser.py` | 9 | unit |
| `unit/test_pipeline.py` | 2 | unit |
| `unit/test_scraper.py` | 6 | unit |
| `integration/test_api.py` | 17 | integration |
| `integration/test_crud.py` | 9 | integration |
| `integration/test_redis.py` | 15 | integration |
| `integration/test_async_api.py` | 3 | integration |
| `integration/test_db.py` | 4 | integration |
| `integration/test_scraper_server.py` | 5 | integration |
| **усього** | **92** | 39 + 53 |

`-m` приймає вираз: `-m "unit and not asyncio"` — лише синхронні unit-тести (33 passed, 59 deselected), `-m "not integration"` — те саме, що `-m unit`.

## Що справжнє, а що підмінене { #what-is-real }

Кожен шар відповідає на своє питання. Різниця між ними — в тому, що в тесті справжнє, а що підмінене:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph U ["unit: 39 тестів"]
        UP["parser, models<br>на fixtures/*.html"]
        US["fetch_one"] --> UM["Mock<br>ClientSession"]
    end
    subgraph I ["integration: 53 тести"]
        TC["TestClient /<br>httpx.AsyncClient"] --> APP["FastAPI app<br>middleware, Depends"]
        APP --> DB["SQLite у пам'яті<br>або PostgreSQL"]
        APP --> RD["fakeredis<br>або Redis"]
        APP --> FS["скрапер-заглушка<br>dependency_overrides"]
        SC["scrape_all_async"] --> TS["TestServer<br>127.0.0.1"]
        GD["справжній get_db"] --> DB
    end

    class UP,US,TC,APP,SC,GD success
    class UM,FS warning
    class DB,RD,TS decision
```

- **зелене** — справжній код застосунку, який тест виконує;
- **жовте** — мок або заглушка: тест вирішує, що вона відповість;
- **синє** — фейк або справжній сервер: поводиться як реальний (SQL, команди Redis, HTTP), лише локально.

**Фейк** — справжня, але спрощена реалізація залежності, яка працює локально: SQLite у пам'яті замість PostgreSQL, fakeredis замість сервера Redis. Чим він відрізняється від мока — у розділі [Локальний HTTP-сервер](fake_server.md).

??? question "Подумай: на схемі `test_scraper_server.py` — integration, хоча він не запускає FastAPI. Чому він не unit?"
    Бо в ньому справжній зовнішній ресурс: HTTP-сервер на `127.0.0.1` і справжнє з'єднання через aiohttp. «Unit» у цьому проєкті означає «без бази, Redis і мережі», а не «не запускає FastAPI». Тест, що відкриває мережеве з'єднання, — уже інтеграційний, навіть якщо з'єднання локальне.

Як обрати підміну для конкретної залежності — схема в розділі [Локальний HTTP-сервер](fake_server.md#choose).

## Правило { #rule }

!!! tip "Правило"
    Шар тесту видно з його розташування: `tests/unit/` — без бази, Redis і мережі, `tests/integration/` — разом з ними. Маркер ставить папка, а не пам'ять автора тесту. Unit-тести запускай після кожної зміни, повний набір — перед комітом і в CI.

## Підсумок { #summary }

1. **Два шари — дві папки.** `tests/unit/` — одна функція без зовнішніх ресурсів, `tests/integration/` — застосунок разом з базою, Redis і HTTP.
2. **`conftest.py` діє на свою папку.** Фікстури бази лежать в `integration/conftest.py`, тож unit-тест їх просто не бачить.
3. **Маркер ставить хук** `pytest_collection_modifyitems` за шляхом файлу — забути його неможливо.
4. **Маркери реєструють у `pytest.ini`**, інакше — `PytestUnknownMarkWarning`. Одруківку в `-m` pytest не ловить: дивись на підсумковий рядок.
5. **`pytest -m unit` — секунда, повний прогін — у кілька разів довше.** Тому перший запускають після кожної зміни.

## Перевір себе { #check }

1. Ти створив `tests/unit/test_cache.py`. Чи потрібно писати в ньому `@pytest.mark.unit`? Чому?
2. Unit-тест падає з `fixture 'client' not found`. Що це означає і що переносити: фікстуру чи тест?
3. `pytest -m integraton` виводить `92 deselected`. Що сталося?
4. Навіщо `Path('tests') / layer`, а не просто рядок `"tests/unit"`?

??? success "Відповіді"

    1. Ні. Хук `pytest_collection_modifyitems` бачить `tests/unit` у шляху і ставить мітку сам.
    2. Тест просить фікстуру з `integration/conftest.py`, тобто йому потрібен застосунок з базою. Отже, це інтеграційний тест: переносити треба тест в `tests/integration/`, а не фікстуру в корінь.
    3. Одруківка в імені маркера. pytest не перевіряє вираз `-m`, а просто не знаходить тестів з міткою `integraton`.
    4. На Windows шлях має вигляд `tests\unit`, і рядок `"tests/unit"` у ньому не знайдеться. `Path` збирає шлях з правильним роздільником для поточної системи.

**Далі:** [Як тестувати парсер на Python: збережені HTML-сторінки](html_fixtures.md) — HTML у файлах і тест конвеєра. Полиці готові; тепер подивимось, на яких **даних** працюють тести парсера і чому рядки, придумані автором тесту, пропустили справжню помилку.

**Офіційна документація:** [Working with custom markers](https://docs.pytest.org/en/stable/example/markers.html) — мітки й вираз `-m`; [Fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) — де тести шукають `conftest.py`.
