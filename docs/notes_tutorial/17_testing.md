---
title: "Тести FastAPI з pytest: приклад на готовому проєкті"
description: "Як тестувати FastAPI через pytest: швидкі та інтеграційні тести, підміна залежностей через dependency_overrides, покриття коду, справжній Redis і CI."
---

# Тести FastAPI з pytest: приклад на готовому проєкті { #testing }

**Коротко.** Тести FastAPI пишуть на pytest: `TestClient` надсилає запити до застосунку без запущеного сервера, а `app.dependency_overrides` підміняє залежності, наприклад вхід користувача чи Redis. Перевіряй код відповіді й дані, а швидкі тести запускай окремо від інтеграційних.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 17 з 24 · [← 16. Права: лише свої дані](16_owner.md) · [18. Claude Code у проєкті →](18_ai_agent.md)
> Код: [`test_01_layers`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_01_layers) — шари тестів, [`test_02_overrides`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_02_overrides) — підміна залежностей і `parametrize`, [`test_03_coverage`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_03_coverage) — покриття, [`test_04_ci`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/test_04_ci) — справжній Redis і CI; головне: [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/tests/conftest.py), [`.coveragerc`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/.coveragerc), [`ci/tests.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/test_04_ci/ci/tests.yml).
> Теорія: [основи pytest](../07_testing/pytest_basics.md), [фікстури](../07_testing/fixtures.md), [тестування FastAPI](../07_testing/testing_fastapi.md), [якість: покриття й мутації](../07_testing/quality.md#coverage), [CI](../10_docker_and_ci/ci_cd.md).

> **Що ти винесеш з цього розділу.** Ти розкладеш тести нотаток на **швидкі** (функція без сервера) і **інтеграційні** (застосунок через HTTP) і запускатимеш їх окремо. Навчишся підміняти залежності: «увійти» Тарасом без токена, вимкнути ліміти, підсунути свій Redis — і побачиш пастку, на якій спотикаються всі. Виміряєш покриття, знайдеш тестом справжню ваду, а потім переконаєшся, що 100 % покриття **не означає** «без помилок». Наостанок ті самі тести підуть на справжній Redis і в CI. Код застосунку за весь розділ не зміниться — крім одного рядка, який знайшов тест.

## Де ми зараз { #where }

Після [розділу 16](16_owner.md) нотатки — маленький сервіс: користувачі, токени, власник, кеш у Redis, два ліміти. Тести є, але це один файл `test_main.py` на 150 рядків, де перемішано все: хеш пароля, міграції, 429, CORS. Щоб перевірити одну функцію, доводиться чекати, поки пройдуть міграції для кожного тесту.

## Історія: «у мене ж працювало» { #story }

Дмитро додав до нотаток пошук за тегами. Прогнав `pytest -q` — зелене, 18 секунд. Відправив Тарасу. Тарас увійшов — і побачив нотатки Олени.

— Тести ж зелені! — каже Дмитро.

— А який тест перевіряє, що я бачу лише свої? — питає Тарас.

Такий тест був. Але Дмитро, щоб не чекати 18 секунд, запускав лише «свій» файл. І так буває щодня: повільні тести не запускають, а незрозумілі тести не читають. Тарас пропонує розібрати тести, як розбирають інструменти в майстерні: що швидке — під рукою, що важке — на окремій полиці, і кожен знає, де що лежить.

??? question "Подумай: що з цього можна перевірити без сервера й бази — хеш пароля, `422` на порожній `title`, «Тарас не бачить нотатку 1», ключ кешу?"
    Хеш пароля, ключ кешу і правило «`title` не порожній» — це звичайні функції й класи: `hash_password`, `NoteCache.key`, модель `NoteCreate`. Їх перевіряють напряму, за мілісекунди. А «Тарас не бачить нотатку 1» — це разом токен, залежності, SQL з `owner_id` і кеш. Таке перевіряють лише через HTTP, на справжньому застосунку.

## Ідея: техогляд автомобіля { #idea }

На техогляді спершу перевіряють **деталі** на стенді: гальмівні колодки, фари, тиск у шинах. Це швидко, і якщо колодка стерта — видно одразу, яка саме. Потім — **пробна поїздка**: усе разом, на справжній дорозі. Вона довша, зате ловить те, чого не видно на стенді: колодки нові, а гальма тягнуть убік.

- **Стенд** — `tests/unit/`: одна функція чи клас, без HTTP, бази й Redis.
- **Пробна поїздка** — `tests/integration/`: `TestClient`, міграції, весь ланцюг залежностей.
- **Манекен замість водія** — `dependency_overrides`: перевірити гальма, не шукаючи водія з правами.
- **Чек-лист інспектора** — покриття: що оглянули, а що пропустили. Чек-лист каже «колеса оглянуто», але не каже, чи оглянуто **уважно**.
- **Конвеєр** — CI: техогляд для кожної машини, а не лише для тих, які механік встиг перевірити.

## Крок 1. Шари: unit та integration { #layers }

### Дві папки й хук, що ставить маркери { #markers }

```text
tests/
├── conftest.py               маркер за папкою; фікстури db_path, client, olena, taras
├── unit/                     12 тестів: security, кеш і rate limit, моделі й журнал
└── integration/              19 тестів: вхід, нотатки, ліміти й middleware, міграції
```

Маркер (`@pytest.mark.unit`) — це мітка на тесті, за якою `pytest -m unit` вибирає, що запускати. Писати мітку в кожному файлі — довго, і її легко забути. Тому мітку ставить **хук** — функція з особливим іменем, яку pytest сам викликає, коли зібрав усі тести:

```python title="test_01_layers/tests/conftest.py (фрагмент)"
def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    """Хук pytest: викликається, коли всі тести знайдено. Додаємо маркер за назвою папки."""
    for item in items:
        layer = Path(item.fspath).parent.name                 # "unit" або "integration"
        if layer in ("unit", "integration"):
            item.add_marker(layer)
```

Маркери оголошено в `pytest.ini`, щоб pytest не попереджав про невідому мітку:

```ini title="test_01_layers/pytest.ini"
[pytest]
testpaths = tests
pythonpath = .
markers =
    unit: одна функція чи клас — без HTTP, бази й Redis
    integration: застосунок цілком через HTTP (TestClient)
```

Запуск:

```text
$ pytest -m unit -q
............                                                             [100%]
12 passed, 19 deselected in 1.29s
$ pytest -m integration -q
19 passed, 12 deselected in 9.62s
```

Секунда проти десяти. Швидкі тести можна запускати після кожного збереження файлу, інтеграційні — перед комітом.

### Unit: функція без сервера { #unit }

```python title="test_01_layers/tests/unit/test_cache_and_limits.py (фрагмент)"
@pytest.fixture
def redis() -> fakeredis.FakeRedis:
    return fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)


def test_cache_key_has_owner_and_ignores_param_order(redis) -> None:
    olena, taras = NoteCache(redis, 1), NoteCache(redis, 2)
    assert olena.key(limit=10, search="") == olena.key(search="", limit=10)
    assert olena.key(limit=10) != taras.key(limit=10)
    assert olena.key(limit=10).startswith("notes:1:list:v0:")
```

Жодного HTTP: створили `NoteCache` і спитали ключ. Якщо тест упаде, винуватця видно з назви — ключ кешу, а не «щось у `GET /notes`». Так само `test_security.py` перевіряє, що хеш солений, а прострочений токен дає `None`, а `test_schemas_and_log.py` — що `NoteUpdate(title=None)` — помилка і що пароль у журналі — `***`.

### Integration: фікстури `db_path`, `client`, `olena`, `taras` { #fixtures }

Фікстура — функція, результат якої pytest передає в тест **за іменем параметра** ([фікстури](../07_testing/fixtures.md)). Вони просять одна одну, і так складається ланцюг:

```python title="test_01_layers/tests/conftest.py (фрагмент)"
@pytest.fixture
def db_path(tmp_path, monkeypatch) -> Path:
    path = tmp_path / "test_notes.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{path}")
    command.upgrade(Config("alembic.ini"), "head")            # migrations/env.py читає DATABASE_URL
    return path


@pytest.fixture
def client(db_path) -> Iterator[TestClient]:
    from notes_app.main import app

    with TestClient(app) as c:                                # with → lifespan: engine і Redis для цього тесту
        yield c


@pytest.fixture
def olena(client) -> dict[str, str]:
    return login(client, "olena")                             # POST /token формою → {"Authorization": "Bearer …"}
```

Кожен тест отримує **свій** файл бази (`tmp_path`), прогнані міграції й свіжий Redis у пам'яті. Тести не заважають один одному, і їх можна запускати в будь-якому порядку.

```python title="test_01_layers/tests/integration/test_notes.py (фрагмент)"
def test_each_user_sees_only_own_notes(client, olena, taras) -> None:
    assert [n["id"] for n in client.get("/notes", headers=olena).json()] == [1, 2, 3]
    assert [n["title"] for n in client.get("/notes", headers=taras).json()] == ["Купити корм коту"]
```

Тест читається як історія: «Олена бачить 1, 2, 3, Тарас — лише свій корм коту». Саме цього тесту бракувало Дмитрові.

```text
$ git diff --no-index --stat auth_04_login_limit test_01_layers          (без README)
 {auth_04_login_limit => test_01_layers}/notes_app/main.py       |  21 ++--
 {auth_04_login_limit => test_01_layers}/pytest.ini              |   6 ++
 {auth_04_login_limit => test_01_layers}/tests/conftest.py       |  54 ++++++++--
 /dev/null => test_01_layers/tests/integration/test_auth.py      |  40 ++++++++
 .../tests/integration/test_limits_and_middleware.py             |  34 +++++++
 .../null => test_01_layers/tests/integration/test_migrations.py |  33 ++++++
 /dev/null => test_01_layers/tests/integration/test_notes.py     |  36 +++++++
 auth_04_login_limit/tests/test_main.py => /dev/null             | 150 ----------------------------
 /dev/null => test_01_layers/tests/unit/test_cache_and_limits.py |  41 ++++++++
 /dev/null => test_01_layers/tests/unit/test_schemas_and_log.py  |  31 ++++++
 /dev/null => test_01_layers/tests/unit/test_security.py         |  32 ++++++
```

У `notes_app/` змінився лише опис у `main.py`.

## Крок 2. Манекен замість водія: `dependency_overrides` { #overrides }

??? question "Подумай: тест «20 нотаток підряд» на кроці 1 неможливий. Чому? І чому кожен тест «від Тараса» спершу робить `POST /token`?"
    Шоста зміна за хвилину — `429`: ліміт з [розділу 14](14_rate_limit.md) працює і в тестах. А `POST /token` — бо `get_current_user` читає токен. Але ці тести перевіряють не вхід, а нотатки. Вхід уже перевірено окремо, тож тут хочеться сказати FastAPI: «вважай, що це Тарас».

У FastAPI залежність можна **підмінити** на час тесту ([офіційний туторіал](https://fastapi.tiangolo.com/uk/advanced/testing-dependencies/)). `app.dependency_overrides` — це словник «справжня функція → підміна». Ключ — сама функція (`get_current_user`), а не анотація `CurrentUser`:

```python title="test_02_overrides/tests/conftest.py (фрагмент)"
@pytest.fixture
def app():
    from notes_app.main import app

    yield app
    app.dependency_overrides.clear()          # після тесту — прибрати, інакше підміна «протече» в наступні


@pytest.fixture
def as_user(app):
    """as_user(2, "taras") — наступні запити від Тараса без токена й без POST /token."""
    def switch(user_id: int, username: str) -> None:
        app.dependency_overrides[get_current_user] = lambda: User(id=user_id, username=username)

    return switch


@pytest.fixture
def no_limits(app) -> None:
    app.dependency_overrides[limit_writes] = lambda: None
    app.dependency_overrides[limit_login] = lambda: None


@pytest.fixture
def redis(app) -> fakeredis.FakeRedis:
    """Redis, який тест бачить сам: можна подивитись ключі й TTL після запиту."""
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
    app.dependency_overrides[get_redis] = lambda: fake
    return fake
```

Ще одна фікстура — **фабрика** `make_note("Хліб", done=True)`: вона створює нотатку через API і повертає її. Тест пише лише те, що для нього важливо.

```python title="test_02_overrides/tests/integration/test_overrides.py (фрагмент)"
@pytest.fixture(autouse=True)
def olena_logged_in(as_user, no_limits) -> None:
    as_user(1, "olena")                      # кожен тест цього файлу — від Олени, без POST /token


def test_switch_user_mid_test(client, as_user) -> None:
    as_user(2, "taras")
    assert [n["title"] for n in client.get("/notes").json()] == ["Купити корм коту"]
    assert client.get("/notes/1").status_code == 404


def test_twenty_notes_without_429(client, make_note) -> None:
    ids = [make_note(f"№{i}")["id"] for i in range(20)]
    assert len(ids) == 20
```

Підмінили лише «хто ти». Сховище, SQL з `owner_id` і кеш — справжні, тому `404` для Тараса — чесний результат.

### Пастка: підміна після старту { #lifespan-trap }

`get_redis` має `scope="lifespan"`: FastAPI викликає її **один раз**, коли застосунок стартує, тобто коли відкривається `TestClient` у фікстурі `client`. pytest створює фікстури в порядку параметрів тесту. Подивись на два варіанти:

```python title="test_02_overrides/tests/integration/test_overrides.py (фрагмент)"
# redis — ПЕРЕД client: get_redis має scope="lifespan", його викликають один раз, коли TestClient стартує.
# Підміна, поставлена після старту, вже нічого не змінить (поміняй місцями — тест упаде).
def test_cache_keys_visible(frozen_clock, redis, client) -> None:
    client.get("/notes?limit=5")
    keys = sorted(redis.keys("notes:*"))
    assert keys == ["notes:1:list:v0:done=None&limit=5&search=&skip=0"]
    assert 0 < redis.ttl(keys[0]) <= 60
```

`frozen_clock` — фікстура з `conftest.py`, яка зупиняє годинник (`time.time`) на час тесту. fakeredis рахує TTL від годинника машини. Якщо той стрибне між записом ключа й перевіркою (у WSL і віртуальних машинах таке буває), TTL «виросте» до `211`, і тест упаде без вини коду. Порядок `redis` і `client` вона не змінює.

Поміняємо `redis, client` на `client, redis` у тимчасовій копії. Запуск:

```text
$ pytest -q tests/integration/test_overrides.py
...F..                                                                   [100%]
___________________________ test_cache_keys_visible ____________________________
    def test_cache_keys_visible(frozen_clock, client, redis) -> None:
        client.get("/notes?limit=5")
        keys = sorted(redis.keys("notes:*"))
>       assert keys == ["notes:1:list:v0:done=None&limit=5&search=&skip=0"]
E       AssertionError: assert [] == ['notes:1:lis...arch=&skip=0']
FAILED tests/integration/test_overrides.py::test_cache_keys_visible - Asserti...
1 failed, 5 passed in 1.66s
```

Ключів `[]`: застосунок уже стартував зі своїм Redis, і кеш пішов туди, а не в наш. Підміна залежності з `scope="lifespan"` діє лише до старту застосунку ([докладно](../07_testing/testing_fastapi.md#lifespan-deps)). Для залежностей на кожен запит (`get_current_user`) порядок не важливий: їх викликають заново для кожного запиту.

### `parametrize`: таблиця випадків { #parametrize }

П'ять різних неправильних тіл `POST /notes` — це не п'ять функцій, а одна функція і таблиця ([`parametrize`](../07_testing/pytest_basics.md#parametrize)):

```python title="test_02_overrides/tests/integration/test_validation.py (фрагмент)"
@pytest.mark.parametrize(
    ("body", "error_type", "field"),
    [
        ({}, "missing", "title"),
        ({"title": ""}, "string_too_short", "title"),
        ({"title": "x" * 201}, "string_too_long", "title"),
        ({"title": "Хліб", "done": "можливо"}, "bool_parsing", "done"),
        ("Хліб", "model_attributes_type", None),
    ],
    ids=["no-title", "empty", "too-long", "done-not-bool", "not-object"],
)
def test_create_422(client, body, error_type, field) -> None:
    response = client.post("/notes", json=body)
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["type"] == error_type
    if field:
        assert error["loc"] == ["body", field]
```

Кожен рядок — окремий тест у звіті. Запуск `pytest -v`:

```text
tests/integration/test_validation.py::test_create_422[no-title] PASSED
tests/integration/test_validation.py::test_create_422[empty] PASSED
tests/integration/test_validation.py::test_create_422[too-long] PASSED
tests/integration/test_validation.py::test_create_422[done-not-bool] PASSED
tests/integration/test_validation.py::test_create_422[not-object] PASSED
tests/integration/test_validation.py::test_list_filters[-titles0] PASSED
tests/integration/test_validation.py::test_list_filters[?search=\u043c\u043e\u043b\u043e\u043a\u043e-titles1] PASSED
tests/integration/test_validation.py::test_list_filters[?done=true-titles2] PASSED
tests/integration/test_validation.py::test_list_filters[?done=false&limit=1&skip=1-titles3] PASSED
tests/integration/test_validation.py::test_note_1_per_user[1-olena-200] PASSED
tests/integration/test_validation.py::test_note_1_per_user[2-taras-404] PASSED
```

Видно, навіщо `ids=`: без них pytest екранує кирилицю в імені (`\u043c…`) і нумерує рядки (`titles0`). Короткі латинські `ids` читаються краще.

## Крок 3. Чек-лист інспектора: покриття { #coverage }

??? question "Подумай: 48 тестів зелені. Як дізнатися, яку частину коду вони взагалі виконали?"
    Треба під час тестів записувати, які рядки виконувались. Це робить `coverage.py`; плагін `pytest-cov` вмикає його ключем `--cov`. Рядок, який не виконав жоден тест, ніхто не перевіряв — там може бути що завгодно.

Запуск на кроці 2, з гілками (`--cov-branch`):

```text
$ pytest --cov=notes_app --cov-branch --cov-report=term-missing -q
Name                            Stmts   Miss Branch BrPart  Cover   Missing
---------------------------------------------------------------------------
notes_app/cache.py                 67      3      4      1    94%   39-41
notes_app/request_log.py           65      1     10      2    96%   40->48, 97
notes_app/routers/users.py         15      1      2      1    88%   24
notes_app/tables.py                19      2      0      0    89%   42, 54
---------------------------------------------------------------------------
TOTAL                             454      7     36      4    98%
```

(Файли зі 100 % тут не показано.) Як читати колонку `Missing`:

- `24` у `users.py` — рядок `raise HTTPException(status_code=409, …)`. Реєстрацію із зайнятим ім'ям не перевіряв жоден тест.
- `39-41` у `cache.py` — гілка «`REDIS_URL` задано»: тести завжди йшли через fakeredis.
- `97` у `request_log.py` — службові сторінки (`/openapi.json`) не логуються. Цього теж ніхто не перевіряв.
- `40->48` — **гілка**: з рядка 40 (`if not logger.handlers:`) жодного разу не перейшли одразу на 48, тобто умова ніколи не була хибною. Без `--cov-branch` цього не видно: усі рядки виконано, але один з двох шляхів — ні.
- `42, 54` — `__repr__` таблиць: рядок для налагодження, поведінки API він не змінює.

Налаштування — у `.coveragerc`, щоб не писати ключі щоразу:

```ini title="test_03_coverage/.coveragerc"
[run]
source = notes_app
# рахувати не лише рядки, а й гілки if: «чи був випадок, коли умова хибна?»
branch = True

[report]
show_missing = True
skip_covered = True
# менше — pytest завершиться з помилкою (у CI — червоний хрестик)
fail_under = 100
# __repr__ — рядок для налагодження, поведінки API не змінює
exclude_also =
    def __repr__
# виконується один раз під час імпорту; друга гілка — лише при повторному імпорті модуля
partial_branches =
    if not logger.handlers:
```

`exclude_also` і `partial_branches` — це **чесні** винятки: кожен з поясненням, чому його не треба тестувати. Виняток без пояснення — спосіб обдурити чек-лист.

### Дописуємо тести за звітом — і знаходимо ваду { #found-bug }

```python title="test_03_coverage/tests/integration/test_gaps.py (фрагмент)"
def test_username_taken_409(client) -> None:                       # routers/users.py: гілка «ім'я зайняте»
    r = client.post("/users", json={"username": "olena", "password": "інший-пароль"})
    assert r.status_code == 409
    assert r.json() == {"detail": "Ім'я olena вже зайняте"}


def test_docs_pages_not_logged(client) -> None:                     # request_log.py: службові сторінки пропускаємо
    # Журнал пише через свій логер (propagate=False), тож caplog його не бачить — додаємо власний обробник
    printed = io.StringIO()
    handler = logging.StreamHandler(printed)
    logger.addHandler(handler)
    try:
        client.get("/openapi.json")
        client.get("/health")
    finally:
        logger.removeHandler(handler)
    printed = printed.getvalue()
    assert "GET /openapi.json" not in printed
    assert "──► GET /health" in printed
```

Другий тест мав просто закрити рядок 97. Але він упав, причому не на `/openapi.json`, а на `/health` — журнал узагалі мовчав. Запуск (з `env.py` кроку 2):

```text
$ pytest -q tests/integration/test_gaps.py
E       AssertionError: assert '──► GET /health' in ''
1 failed, 1 passed in 0.49s
```

Причина — у `migrations/env.py`. Фікстура `db_path` запускає міграції з коду, в тому самому процесі. `env.py` налаштовує логи з `alembic.ini` через `logging.config.fileConfig`, а той за замовчуванням **вимикає всі вже створені логери**, серед них і `notes.requests`. Коли міграції запускають командою в терміналі, це непомітно, бо там окремий процес. А коли з коду (тести, міграції під час старту сервера), журнал запитів мовчки зникає. Виправлення — один аргумент:

```python title="test_03_coverage/migrations/env.py (фрагмент)"
    # disable_existing_loggers=False: інакше міграція, запущена з коду (тести, conftest), вимикає
    # вже створені логери — і журнал запитів notes.requests замовкає. Знайшов тест test_docs_pages_not_logged.
    fileConfig(config.config_file_name, disable_existing_loggers=False)
```

Звіт покриття вказав на рядок без тесту, тест показав, що ця частина коду працює не так, як ми думали. Для цього покриття й потрібне.

Гілку «`REDIS_URL` задано» перевіряє unit-тест з `monkeypatch`: він підміняє `Redis.from_url` на час тесту, і перевіряється **наш** код (прочитав змінну, передав адресу), а не бібліотека redis:

```python title="test_03_coverage/tests/unit/test_redis_url.py (фрагмент)"
def test_get_redis_uses_url(monkeypatch) -> None:
    calls = []
    fake = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)

    def fake_from_url(url: str, **options):
        calls.append((url, options))
        return fake

    monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/15")
    monkeypatch.setattr(cache.Redis, "from_url", fake_from_url)

    dependency = cache.get_redis()                  # генератор: до yield — старт, після — зупинка
    assert next(dependency) is fake
    assert calls == [("redis://localhost:6379/15", {"decode_responses": True})]
    dependency.close()                              # finally: client.close()
```

```text
$ pytest --cov -q
Name    Stmts   Miss Branch BrPart  Cover   Missing
---------------------------------------------------
TOTAL     450      0     36      0   100%

16 files skipped due to complete coverage.
Required test coverage of 100.0% reached. Total coverage: 100.00%
51 passed in 21.38s
```

### 100 % — ще не «без помилок» { #coverage-lies }

??? question "Подумай: покриття 100 %. Прибираємо `owner_id` з ключа кешу — ту саму ваду з розділу 16. Скільки покаже покриття?"
    Ті самі 100 %. Покриття рахує, які рядки **виконались**, а не чи правильно вони працюють. Рядок `return f"notes:list:v{version}:" + …` виконується так само, як і правильний.

Перевіримо на тимчасовій копії `test_03_coverage`: у `cache.py` замінимо `f"notes:{self.owner_id}:list` на `f"notes:list`. Запуск:

```text
$ pytest --cov -q
TOTAL     450      0     36      0   100%
Required test coverage of 100.0% reached. Total coverage: 100.00%
FAILED tests/integration/test_notes.py::test_each_user_sees_only_own_notes - ...
FAILED tests/integration/test_overrides.py::test_cache_keys_visible - Asserti...
FAILED tests/unit/test_cache_and_limits.py::test_cache_key_has_owner_and_ignores_param_order
FAILED tests/unit/test_cache_and_limits.py::test_invalidate_only_own_version
4 failed, 47 passed in 15.79s
```

Покриття не помітило нічого, а **чотири `assert`** помітили. Ось що бачить перший з них:

```text
E       AssertionError: assert ['Купити моло...звонити мамі'] == ['Купити корм коту']
E         At index 0 diff: 'Купити молоко' != 'Купити корм коту'
```

Тарас отримав з кешу список Олени. Покриття показує, куди тести **не дійшли**. Чи вони **щось перевіряють** там, куди дійшли, — вирішують лише `assert`. Те, що ми зробили руками («зламай код — чи впаде тест?»), автоматизує [мутаційне тестування](../07_testing/quality.md#mutation).

## Крок 4. Справжній Redis і конвеєр { #ci }

??? question "Подумай: fakeredis — імітація. Чого вона може не вміти так, як справжній Redis?"
    Чогось, що залежить від реального сервера: точного часу життя ключів, нових команд і прапорців (наприклад, `EXPIRE … NX`), поведінки під навантаженням. Імітація чесна рівно настільки, наскільки її автори встигли повторити Redis. Тому ті самі тести варто хоча б інколи проганяти на справжньому сервері.

### Ті самі тести — на справжньому Redis { #real-redis }

Застосунок уже вміє брати `REDIS_URL`. Але справжній Redis один на всі тести: лічильник лімітів з попереднього тесту дав би `429` наступному. Тому перед кожним тестом базу чистять (`FLUSHDB`), і лише базу `/15`, щоб випадково не стерти дані розробки:

```python title="test_04_ci/tests/conftest.py (фрагмент)"
@pytest.fixture(autouse=True)
def clean_real_redis() -> None:
    url = os.environ.get("REDIS_URL")
    if url:
        assert url.rstrip("/").split("/")[-1] == "15", "для тестів — лише база Redis /15: FLUSHDB стирає все"
        from redis import Redis

        with Redis.from_url(url) as client:
            client.flushdb()
```

Два тести мають сенс лише на справжньому сервері: вони позначені `skipif` і без `REDIS_URL` пропускаються:

```python title="test_04_ci/tests/integration/test_real_redis.py (фрагмент)"
pytestmark = pytest.mark.skipif(not os.environ.get("REDIS_URL"), reason="потрібен REDIS_URL — справжній Redis")


def test_window_really_expires(real) -> None:
    limiter = RateLimiter(real, limit=1, window=1)
    assert limiter.hit("1.2.3.4", "write")[0] is True
    assert limiter.hit("1.2.3.4", "write")[0] is False
    time.sleep(1.1)                                                 # Redis сам видалив ключ після EXPIRE
    assert limiter.hit("1.2.3.4", "write")[0] is True
```

Запуски: без Redis, з Redis 7 у Docker і з чужою базою:

```text
$ pytest -q -rs
SKIPPED [1] tests/integration/test_real_redis.py:23: потрібен REDIS_URL — справжній Redis
SKIPPED [1] tests/integration/test_real_redis.py:29: потрібен REDIS_URL — справжній Redis
52 passed, 2 skipped in 19.38s

$ docker compose up -d redis
$ REDIS_URL=redis://localhost:6390/15 pytest --cov -q
16 files skipped due to complete coverage.
Required test coverage of 100.0% reached. Total coverage: 100.00%
54 passed in 22.59s

$ REDIS_URL=redis://localhost:6390/0 pytest -q
E           AssertionError: для тестів — лише база Redis /15: FLUSHDB стирає все
```

### Покриття залежить від середовища { #coverage-env }

Перш ніж з'явився останній тест кроку 4, запуск з `REDIS_URL` давав інше покриття. Запуск без нього:

```text
$ REDIS_URL=redis://localhost:6390/15 pytest --cov -q
notes_app/cache.py      67      2      4      1    96%   43-44
TOTAL                  450      2     36      1    99%
FAIL Required test coverage of 100.0% not reached. Total coverage: 99.38%
53 passed in 14.60s
```

З `REDIS_URL` жоден тест не йде гілкою «адреси немає — беремо fakeredis» (`cache.py`, 43–44). Локально 100 %, у CI 99,38 %. Гілку, яку вибирає змінна оточення, треба перевіряти явно:

```python title="test_04_ci/tests/unit/test_redis_url.py (фрагмент)"
def test_get_redis_without_url_is_fakeredis(monkeypatch) -> None:
    monkeypatch.delenv("REDIS_URL", raising=False)
    dependency = cache.get_redis()
    assert isinstance(next(dependency), fakeredis.FakeRedis)
    dependency.close()
```

### CI: тести на кожен push { #pipeline }

Тести, які запускають «коли згадаєш», не захищають. CI (неперервна інтеграція) запускає їх на сервері GitHub для кожного `push` і pull request ([розділ про CI](../10_docker_and_ci/ci_cd.md)):

```yaml title="test_04_ci/ci/tests.yml (фрагмент)"
jobs:
  unit:                                   # швидкі: без Redis — помилка видна за хвилину
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install -r requirements.txt
      - run: pytest -m unit -q

  integration:                            # застосунок цілком + справжній Redis у контейнері-сервісі
    needs: unit                           # лише якщо швидкі пройшли
    runs-on: ubuntu-latest
    services:
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
        options: --health-cmd "redis-cli ping" --health-interval 2s --health-retries 10
    env:
      REDIS_URL: redis://localhost:6379/15
    steps:
      # ... checkout, setup-python, pip install — як вище
      - run: pytest --cov -q              # усі тести + покриття; fail_under = 100 з .coveragerc
```

Тут зійшлося все з цього розділу: маркери ділять конвеєр на швидкий і повільний етапи, `services` піднімає справжній Redis, `REDIS_URL` з `/15` проходить перевірку `clean_real_redis`, а `fail_under` не пропустить зменшення покриття. Щоб файл запрацював, поклади його в `.github/workflows/tests.yml` свого репозиторію.

## Django: те саме, інакше { #django }

| Що | FastAPI + pytest (цей розділ) | Django |
|---|---|---|
| запуск | `pytest`, `pytest -m unit` | `python manage.py test`, `--tag` / `--exclude-tag` |
| тестова база | фікстура `db_path`: свій файл SQLite + `alembic upgrade head` | `TestCase` сам створює тестову базу з міграцій, кожен тест — у транзакції з відкатом |
| спільні дані | фікстури, `autouse` | `setUp`, `setUpTestData` |
| клієнт | `TestClient(app)` | `Client`, у DRF — `APIClient` |
| «увійти» без пароля | `dependency_overrides[get_current_user]` | `client.force_login(user)`, `APIClient.force_authenticate(user)` |
| вимкнути ліміт чи змінити налаштування | `dependency_overrides[limit_writes] = lambda: None` | `@override_settings(REST_FRAMEWORK=…)` |
| підмінити атрибут | `monkeypatch.setattr` | `unittest.mock.patch` |
| таблиця випадків | `@pytest.mark.parametrize` | `self.subTest(...)` у циклі (або pytest-django) |
| покриття | `pytest --cov` | `coverage run manage.py test` → `coverage report` |

Головна різниця — та сама, що й скрізь у цій книзі. Django дає готову тестову базу і `force_login`, бо знає свою модель `User` і свою ORM. FastAPI не знає ні того, ні іншого, зате має одну загальну річ — підміну **будь-якої** залежності. «Увійти», «вимкнути ліміт» і «підсунути Redis» роблять одним і тим самим способом.

Django-книга: [тестування Django](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/django_testing_full/), [моки й патчі](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/mocking_and_patching_full/), [тести REST API](https://nikoriak.dev/notes_chat_app/tutorials/10_rest_api/testing/).

## Порівняння між кроками { #diff }

```text
$ git diff --no-index --stat test_01_layers test_02_overrides          (без README)
 {test_01_layers => test_02_overrides}/notes_app/main.py         | 14 +++----
 {test_01_layers => test_02_overrides}/tests/conftest.py         | 62 +++++++++++++++++++++++++++++
 .../tests/integration/test_overrides.py                         | 44 ++++++++++++++++++++
 .../tests/integration/test_validation.py                        | 46 +++++++++++++++++++++

$ git diff --no-index --stat test_02_overrides test_03_coverage        (без README)
 /dev/null => test_03_coverage/.coveragerc                    | 20 ++++++++++++++++++++
 {test_02_overrides => test_03_coverage}/migrations/env.py    |  4 +++-
 {test_02_overrides => test_03_coverage}/notes_app/main.py    | 20 +++++++++++---------
 {test_02_overrides => test_03_coverage}/requirements.txt     |  1 +
 /dev/null => test_03_coverage/tests/integration/test_gaps.py | 26 ++++++++++++++++++++++++++
 /dev/null => test_03_coverage/tests/unit/test_redis_url.py   | 25 +++++++++++++++++++++++++

$ git diff --no-index --stat test_03_coverage test_04_ci               (без README)
 /dev/null => test_04_ci/ci/tests.yml                          | 35 +++++++++++++++++++++++++++++++
 /dev/null => test_04_ci/docker-compose.yml                    |  8 +++++++
 {test_03_coverage => test_04_ci}/notes_app/main.py            | 22 +++++++++----------
 {test_03_coverage => test_04_ci}/tests/conftest.py            | 15 +++++++++++++
 /dev/null => test_04_ci/tests/integration/test_real_redis.py  | 34 ++++++++++++++++++++++++++++++
 {test_03_coverage => test_04_ci}/tests/unit/test_redis_url.py |  9 ++++++++
```

У `notes_app/` за чотири кроки змінювався лише опис у `main.py`. Єдина зміна поведінки — `migrations/env.py`, і її знайшов тест.

## Що спробувати { #try }

1. У `test_02_overrides` прибери `app.dependency_overrides.clear()` з фікстури `app` і запусти `pytest -q`. Які тести впадуть і чому саме вони? А якщо запустити лише `tests/integration/test_validation.py`?
2. Додай до `test_create_422` рядок `({"title": "Хліб", "extra": 1}, ...)`. Що відповість сервер — `422` чи `201`? Чому?
3. Запусти `pytest --cov --cov-report=html` і відкрий `htmlcov/index.html`: як позначено частково покриту гілку?
4. Зламай `RateLimiter` так, щоб він не ставив `EXPIRE`. Який тест упаде на fakeredis, а який — лише на справжньому Redis?
5. Встанови `pytest-randomly` і прожени тести кілька разів у випадковому порядку. Чи вони справді незалежні?

## Перевір себе { #questions }

??? question "Чому маркер `unit` ставить хук у `conftest.py`, а не декоратор у кожному файлі?"
    Мітка залежить лише від папки, тож одне правило в одному місці замінює десятки декораторів. Новий файл у `tests/unit/` отримує мітку сам, забути її неможливо.

??? question "Чому підміну `get_redis` треба поставити до `client`, а `get_current_user` — коли завгодно?"
    `get_redis` має `scope="lifespan"`: її викликають один раз, на старті `TestClient`. Підміна після старту вже нічого не змінює. `get_current_user` викликають на кожен запит, тож вона бере підміну, яка діє на момент запиту.

??? question "Що підмінює `as_user`, а що лишається справжнім? Чому тоді `404` для Тараса — чесний результат?"
    Підмінено лише відповідь на питання «хто ти». Сховище з `WHERE owner_id = ?`, кеш і роутер — справжні, тож `404` дає та сама логіка, що й у продакшені.

??? question "Покриття 100 %, а Тарас бачить нотатки Олени. Як таке можливе?"
    Покриття рахує виконані рядки, а не перевірені. Рядок з неправильним ключем виконується так само, як правильний. Ваду ловлять лише тести з `assert` на поведінку, як-от «Тарас бачить лише свій корм коту».

??? question "Чому з `REDIS_URL` покриття впало до 99,38 % і чому це добре, що CI це помітив?"
    Під `REDIS_URL` жоден тест не йде гілкою з fakeredis, і вона лишається неперевіреною. Без `fail_under` у CI ми б не дізналися, що частина коду в цьому середовищі ніким не перевіряється.

??? question "Навіщо `clean_real_redis` вимагає саме базу `/15`?"
    `FLUSHDB` стирає всю базу Redis. Окрема база для тестів і перевірка в коді не дадуть одним необережним `REDIS_URL` стерти дані розробки.

## Що далі { #next }

**Точка росту.** Нотатки тепер не лише вміють усе, а й **доводять** це тестами на кожен push. А коли кожну зміну можна перевірити однією командою, частину роботи можна доручити помічникові, якому не довіряєш наосліп, — AI-агентові, [розділ 18](18_ai_agent.md).

Документація: [FastAPI: тестування](https://fastapi.tiangolo.com/uk/tutorial/testing/), [FastAPI: тестування з підміною залежностей](https://fastapi.tiangolo.com/uk/advanced/testing-dependencies/), [pytest](https://docs.pytest.org/en/stable/), [pytest: фікстури](https://docs.pytest.org/en/stable/how-to/fixtures.html), [pytest: parametrize](https://docs.pytest.org/en/stable/how-to/parametrize.html), [pytest-cov](https://pytest-cov.readthedocs.io/en/latest/), [coverage.py: гілки](https://coverage.readthedocs.io/en/latest/branch.html), [coverage.py: виключення](https://coverage.readthedocs.io/en/latest/excluding.html).
