---
title: "pytest fixtures: приклади, scope, yield і conftest.py"
description: "Що таке фікстури pytest і навіщо вони: дані за іменем параметра, прибирання після yield, scope, conftest.py, tmp_path і monkeypatch на прикладах."
---

# pytest fixtures: приклади, scope, yield і conftest.py

**Коротко.** Фікстура – це функція з `@pytest.fixture`, яка готує дані для тесту. Тест отримує її результат, коли називає її параметром. Код після `yield` прибирає за собою навіть після падіння. За замовчуванням фікстура нова для кожного тесту, а спільні лежать у `conftest.py`.

> **Що ти винесеш з цього розділу.** Спершу ти підготуєш дані для перевірок вручну: глобальна змінна «для всіх», змінна середовища, тимчасова папка з `try/finally`. Побачиш, як перевірки, кожна з яких окремо правильна, ламають одна одну. Потім те саме зроблять фікстури pytest: свіжий об'єкт для кожного тесту за іменем параметра, прибирання після `yield`, яке виконується навіть після падіння, scope — скільки живе ресурс, `conftest.py` — де лежать спільні фікстури, і вбудовані `tmp_path`, `monkeypatch`, `capsys`.
>
> Код: [`examples/testing`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing) — [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/conftest.py), [`tests/test_fixtures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_fixtures.py), [`demos/plain_setup.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/plain_setup.py), [`demos/test_first_fixture.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_first_fixture.py), [`demos/test_fixture_errors.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_fixture_errors.py), [`demos/test_scope_leak.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/demos/test_scope_leak.py). Час і адреси об'єктів залежать від машини.
>
> **Як читати.** У розділі є питання «Подумай». Спершу дай відповідь сам, хоч навмання, і лише потім розгорни підказку.

## Історія: «окремо зелений, разом червоний» { #story }

Дмитро пише тести для розсилки дайджесту News Hub. Функція `send_digest(subscribers, titles, mailer)` надсилає лист кожному підписнику через `mailer` — об'єкт з методом `send`. У тестах справжня пошта не потрібна, тож Дмитро підставляє `FakeMailer`: він нічого не надсилає, а складає листи в список `outbox` ([детально про підміни — наступний розділ](test_doubles.md)).

Щоб не писати `FakeMailer()` у кожному тесті, він створює його один раз на початку файлу. Тест для Олени зелений. Тест для Тараса, запущений окремо, теж зелений. А разом — червоний: Тарас «отримав» і лист Олени.

Тиждень по тому Дмитро додає тест, що задає змінну середовища `SMTP_HOST=mail.test`. Новий тест зелений, а от тест «за замовчуванням пошта йде на `127.0.0.1`», що до того завжди проходив, тепер падає — але лише тоді, коли йде після нового.

??? question "Подумай: обидва тести окремо правильні. Що в них спільного, через що вони ламають один одного?"
    Спільний **стан**, який один тест змінює, а інший читає: об'єкт `FakeMailer` зі списком листів в одному випадку, змінні середовища процесу — в другому. Перший тест залишає по собі «сміття», а другий очікує чистоти.

    Ліки — два правила: **кожен тест отримує свіжі дані** і **кожен тест прибирає за собою**, навіть коли впав. Спершу подивимось, як виконати ці правила вручну, а потім — як їх виконує pytest.

## Спершу — простий Python { #plain-python }

Без pytest підготовка — це звичайний код: глобальна змінна, яку «підготували раз для всіх», зміна `os.environ` і тимчасова папка, яку треба не забути видалити. Ось чотири перевірки і маленький «запускач», що ловить `AssertionError` і друкує, що впало:

```python title="demos/plain_setup.py (фрагмент)"
SHARED = FakeMailer()                     # «підготуємо раз для всіх» — глобальна змінна модуля


def check_olena() -> None:
    SHARED.send("olena@example.com")
    assert SHARED.outbox == ["olena@example.com"], SHARED.outbox


def check_taras() -> None:
    SHARED.send("taras@example.com")
    assert SHARED.outbox == ["taras@example.com"], SHARED.outbox


def check_smtp_host() -> None:
    os.environ["SMTP_HOST"] = "mail.test"          # змінили середовище… і забули повернути
    assert os.environ["SMTP_HOST"] == "mail.test"


def check_default_host() -> None:
    assert os.getenv("SMTP_HOST", "127.0.0.1") == "127.0.0.1", os.getenv("SMTP_HOST")


def check_file_with_cleanup() -> None:
    folder = Path(tempfile.mkdtemp())              # підготовка
    try:
        (folder / "digest.txt").write_text("Перша\n", encoding="utf-8")
        assert (folder / "digest.txt").read_text(encoding="utf-8") == "Перша\n"
    finally:
        shutil.rmtree(folder)                      # прибирання — у кожній перевірці своє try/finally
    print(f"    папка після прибирання існує: {folder.exists()}")
```

`FakeMailer` у цьому скрипті спрощений: `send(to)` просто дописує адресу в `outbox`. Після `assert` стоїть повідомлення (`, SHARED.outbox`) — так звичайний `assert` хоча б покаже значення, якого ми не очікували.

??? question "Подумай: у якому порядку запуску впаде `check_taras`? А `check_default_host`?"
    `check_taras` впаде, якщо перед ним виконався `check_olena`: у спільному `SHARED.outbox` уже лежить лист Олени. `check_default_host` впаде, якщо перед ним виконався `check_smtp_host`: змінна `SMTP_HOST` лишилась у процесі. Запуск:

    ```text
    $ python demos/plain_setup.py
    1. порядок: olena, taras
      check_olena: ok
      check_taras: ВПАЛА, бачимо ['olena@example.com', 'taras@example.com']
    2. лише taras (новий старт — новий SHARED)
      check_taras: ok
    3. порядок: default_host, smtp_host, default_host
      check_default_host: ok
      check_smtp_host: ok
      check_default_host: ВПАЛА, бачимо mail.test
    4. файл з try/finally
        папка після прибирання існує: False
      check_file_with_cleanup: ok
    ```

    Та сама перевірка `check_default_host` спершу зелена, а через два рядки — червона. Код перевірки не змінився; змінилося те, що виконалось перед нею.

??? question "Подумай: як виправити ці перевірки без бібліотек? І що в цьому виправленні болить?"
    Створювати `FakeMailer()` усередині кожної перевірки, а кожну зміну середовища загорнути в `try/finally`, як з папкою: запам'ятати старе значення, змінити, а у `finally` повернути. Працює, але:

    1. **Підготовка й прибирання повторюються** в кожній перевірці. Десять перевірок з папкою — десять однакових `try/finally`.
    2. **Прибирання легко забути.** `check_smtp_host` написаний «нормально», і саме забуте прибирання зламало чужу перевірку.
    3. **Дорогу підготовку не поділити.** Створити базу з таблицями для кожної перевірки — повільно, а одна спільна база — знову спільний стан. Потрібен спосіб сказати «це — раз на файл, а це — для кожної перевірки».
    4. **Не видно, що потрібно перевірці.** Щоб дізнатися, від чого залежить `check_taras`, треба читати її тіло й шукати глобальні імена.

## Проблема { #problem }

Тестам API потрібні база з таблицями, клієнт, фейкова пошта; тестам файлів — тимчасова папка; тестам налаштувань — змінні середовища. Якщо кожен тест готує це сам, у файлі сорок однакових початків, а прибирання (закрити з'єднання, видалити файл, повернути змінну) забувають — і наступний тест бачить чуже сміття. Або навпаки: підготовку виносять у глобальну змінну модуля, і тести починають залежати від порядку запуску. Саме це ми й побачили: дві правильні перевірки, які разом червоні.

Головна ознака цієї хвороби — **тест зелений окремо і червоний разом з іншими**. Її важко ловити: окремий запуск не відтворює помилку, а повний прогін показує її не там, де вона виникла.

## Як це вирішує pytest { #solution }

**Фікстура** pytest — функція, що готує ресурс для тесту і прибирає після нього. Тест отримує її результат за **іменем параметра**. Кожен біль простого скрипта має свою відповідь:

| Біль простого скрипта | Що робить фікстура |
|---|---|
| глобальна змінна — один об'єкт на всіх | за замовчуванням фікстура викликається **заново для кожного тесту** |
| `try/finally` у кожній перевірці | прибирання пишуть **один раз** — після `yield` у фікстурі; pytest виконує його навіть після падіння тесту |
| дорогу підготовку не поділити | **scope**: `session` — раз на прогін, `module` — раз на файл, `function` — для кожного тесту |
| не видно, що потрібно перевірці | усе, що потрібно тесту, — у його **параметрах** |
| спільну підготовку копіюють між файлами | фікстури з **`conftest.py`** бачать усі тести папки, без імпорту |
| зміну `os.environ` треба повертати вручну | вбудована фікстура **`monkeypatch`** повертає все сама |
| тимчасову папку треба видаляти | вбудована фікстура **`tmp_path`** дає нову папку для кожного тесту |

Ця сторінка — про те, як фікстури створюються, скільки живуть, де лежать і які вбудовані фікстури є в pytest.

## Перша фікстура: дані за іменем параметра { #basics }

Перепишемо `check_olena` і `check_taras` тестами з фікстурою. Фікстура — звичайна функція з декоратором `@pytest.fixture`. `print` тут лише для того, щоб побачити, коли pytest її викликає:

```python title="demos/test_first_fixture.py (фрагмент)"
@pytest.fixture
def mailer() -> FakeMailer:
    print("\n  [mailer] новий FakeMailer")
    return FakeMailer()


def test_olena(mailer: FakeMailer) -> None:
    send_digest(["olena@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["olena@example.com"]


def test_taras(mailer: FakeMailer) -> None:
    send_digest(["taras@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["taras@example.com"]
```

Тут уже справжні `FakeMailer` з [`tests/fakes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/fakes.py) і `send_digest` з [`newsapp/digest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/newsapp/digest.py); `sent_to()` повертає список адрес з `outbox`.

??? question "Подумай: скільки разів надрукується «новий FakeMailer»? І чи впаде `test_taras`, як `check_taras` у скрипті?"
    Двічі — по разу на тест, — і `test_taras` зелений. Перші два рядки звіту (`-s` вимикає перехоплення `print`):

    ```text
    $ pytest -q -s demos/test_first_fixture.py

      [mailer] новий FakeMailer
    .
      [mailer] новий FakeMailer
    .
    ```

    Кожна крапка — тест, що пройшов, і перед кожною — свій `FakeMailer`. Тест Тараса не бачить листа Олени, бо отримує інший об'єкт.

Що тут сталося:

- Тест не викликає `mailer()` — pytest бачить параметр `mailer`, знаходить фікстуру з таким іменем, викликає її й передає результат.
- Кожен тест отримує **свій** результат (scope `function` за замовчуванням): тести не впливають один на одного.
- Тип у підказці (`mailer: FakeMailer`) pytest не використовує — лише ім'я. Підказка потрібна людям і mypy.

### Фікстура просить фікстуру { #basics-chain }

У прикладі `examples/testing` фікстура `mailer` лежить у `tests/conftest.py` — без `print`, але так само проста:

```python title="tests/conftest.py (фрагмент)"
@pytest.fixture
def mailer() -> FakeMailer:
    return FakeMailer()
```

```python title="tests/test_api.py (фрагмент)"
def test_digest_goes_through_fake_mailer(client: TestClient, mailer: FakeMailer) -> None:
    client.post("/articles", json=BUDGET)
    report = client.post("/digest", json={"subscribers": ["olena@example.com"]}).json()
    assert report == {"sent": ["olena@example.com"], "failed": []}
    assert mailer.outbox[0][2] == "• Уряд ухвалив бюджет"
```

Фікстура просить інші фікстури так само, як тест. `client` просить `db` і `mailer`, а `db` — `engine`. Виходить ланцюг: тест → `client` → (`db` → `engine`) і `mailer`.

??? question "Подумай: тест просить і `client`, і `mailer`, а `client` теж просить `mailer`. Скільки об'єктів `FakeMailer` буде створено для цього тесту?"
    Один. **У межах одного тесту кожна фікстура створюється раз**, і всі, хто її просить, отримують той самий об'єкт. Тому тест бачить у своєму `mailer.outbox` лист, який надіслав застосунок через `client`. Якби об'єктів було два, тест перевіряв би порожню «скриньку», у яку ніхто не писав.

Немає такої фікстури — помилка ще до запуску тесту, зі списком доступних:

```text
E       fixture 'mailr' not found
>       available fixtures: _asyncio_loop_factory, …, capsys, …, client, cov, db, doctest_namespace, engine, event_loop_policy, …, mailer, make_article, monkeypatch, …, tmp_path, tmp_path_factory, …, worker_id
>       use 'pytest --fixtures [testpath]' for help on them.
```

У списку — і фікстури прикладу (`client`, `db`, `mailer`), і вбудовані, і ті, що додали плагіни (`cov` — pytest-cov, `worker_id` — pytest-xdist).

## `yield`: прибирання після тесту { #yield }

Тепер `check_smtp_host` — перевірка, що змінила середовище й забула повернути. У фікстурі підготовка і прибирання стоять поруч, розділені `yield`:

```python title="demos/test_first_fixture.py (фрагмент)"
@pytest.fixture
def smtp_host() -> Iterator[str]:
    old = os.environ.get("SMTP_HOST")
    os.environ["SMTP_HOST"] = "mail.test"                  # підготовка — до yield
    print("\n  [smtp_host] SMTP_HOST=mail.test")
    yield "mail.test"                                      # тут виконується тест
    if old is None:                                        # прибирання — після yield
        os.environ.pop("SMTP_HOST", None)
    else:
        os.environ["SMTP_HOST"] = old
    print(f"  [smtp_host] повернули SMTP_HOST={os.environ.get('SMTP_HOST')}")


def test_host_is_set(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == smtp_host


def test_fails_but_cleanup_runs(smtp_host: str) -> None:
    assert os.environ["SMTP_HOST"] == "інший"
```

Як це працює: фікстура з `yield` — генератор. pytest викликає її і доходить до `yield` — це підготовка; значення після `yield` отримує тест. Коли тест завершився, pytest «продовжує» генератор, і виконується код після `yield` — прибирання.

??? question "Подумай: другий тест навмисно червоний. Чи повернеться `SMTP_HOST`, якщо тест упав на `assert`?"
    Повернеться. Решта того самого запуску:

    ```text
      [smtp_host] SMTP_HOST=mail.test
    .  [smtp_host] повернули SMTP_HOST=None

      [smtp_host] SMTP_HOST=mail.test
    F  [smtp_host] повернули SMTP_HOST=None
    ...
    >       assert os.environ["SMTP_HOST"] == "інший"
    E       AssertionError: assert 'mail.test' == 'інший'
    ...
    1 failed, 3 passed in 0.35s
    ```

    Після `F` (тест упав) все одно надруковано «повернули». Код після `yield` виконується, **навіть якщо тест упав**: pytest відновлює генератор фікстури в будь-якому разі. Це той самий `try/finally` зі скрипта, але написаний один раз — для всіх тестів, що просять `smtp_host`.

Вбудована фікстура `monkeypatch` ([нижче](#monkeypatch)) робить саме це — запам'ятовує й повертає змінні середовища, — тож свою `smtp_host` писати не доведеться. Тут вона лише показує механізм.

Ось як `yield` використовує фікстура `client` прикладу:

```python title="tests/conftest.py (фрагмент)"
@pytest.fixture
def client(db: Session, mailer: FakeMailer) -> Iterator[TestClient]:
    """API над тестовою сесією і фейковою поштою; lifespan запускається (with), підміни прибираються."""
    ...
    app.dependency_overrides[get_db] = test_get_db
    app.dependency_overrides[get_mailer] = lambda: mailer
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
```

Прибирання йде у **зворотному** порядку: спершу `client` (вийти з `with`, прибрати підміни), потім `db` (відкотити транзакцію), потім `engine`, якщо його scope закінчився. Так само, як вкладені `with`: що відкрили останнім, закривають першим. Що таке `dependency_overrides` і `with TestClient` — [Тестування FastAPI](testing_fastapi.md#overrides).

Альтернатива `yield` — `request.addfinalizer(функція)`: зручно, коли прибирань кілька і реєструються вони по ходу підготовки.

### Коли падає сама фікстура { #fixture-errors }

Прибирання після `yield` захищає від падіння **тесту**. А якщо впаде сама фікстура?

```python title="demos/test_fixture_errors.py (фрагмент)"
@pytest.fixture
def broken_setup() -> Iterator[str]:
    raise ConnectionError("SMTP-сервер не відповідає")     # до yield: тест навіть не запуститься
    yield "ніколи"


@pytest.fixture
def broken_teardown() -> Iterator[str]:
    yield "ресурс"
    raise RuntimeError("не вдалося закрити з'єднання")     # після yield: тест уже пройшов
```

??? question "Подумай: тест, що просить `broken_teardown`, сам по собі правильний. Як pytest його позначить — `.`, `F` чи щось третє?"
    Щось третє — `E`, помилка (error), а не падіння (failure):

    ```text
    $ pytest -q demos/test_fixture_errors.py
    EE.E                                                                     [100%]
    ______________________ ERROR at setup of test_setup_fails ______________________
    >       raise ConnectionError("SMTP-сервер не відповідає")     # до yield: тест навіть не запуститься
    E       ConnectionError: SMTP-сервер не відповідає
    ___________________ ERROR at teardown of test_teardown_fails ___________________
    >       raise RuntimeError("не вдалося закрити з'єднання")     # після yield: тест уже пройшов
    E       RuntimeError: не вдалося закрити з'єднання
    1 passed, 3 errors in 0.55s
    ```

    `test_teardown_fails` отримав і `.` (сам тест пройшов), і `E` (`ERROR at teardown`). А `test_setup_fails` не виконувався зовсім: `ERROR at setup`. Перший `E` у рядку прогресу — ще одна помилка фікстур, про неї [нижче](#scope).

`F` означає «тест перевірив і знайшов помилку в коді», `E` — «тест не зміг навіть почати або закінчити: зламалась підготовка». Шукати причину треба в різних місцях: при `E` — у фікстурі.

Якщо фікстура впала **до** `yield`, її власне прибирання не виконається — генератор так і не дійшов до `yield`. Тож ресурс, створений у фікстурі до місця падіння, треба прибирати `try/finally` або контекстним менеджером (як `with TestClient(app)` у `client`).

## Як працює всередині { #mental-model }

pytest дивиться на параметри тесту, знаходить фікстури з такими іменами, будує з них граф (фікстура теж може просити фікстури) і виконує його від найширшого scope до найвужчого. Код до `yield` — підготовка, після — прибирання у зворотному порядку. Ось реальний прогін двох тестів, що просять `per_test`, яка просить `expensive` (scope `module`), і тесту з `tmp_path`:

```python title="tests/test_fixtures.py (фрагмент)"
@pytest.fixture(scope="module")
def expensive() -> Iterator[str]:
    """Дорога підготовка (з'єднання, сервер) — раз на модуль."""
    EVENTS.clear()                           # той самий процес може зібрати модуль ще раз (mutmut, IDE)
    EVENTS.append("module: setup")
    yield "ресурс"
    EVENTS.append("module: teardown")


@pytest.fixture
def per_test(expensive: str) -> Iterator[str]:
    """Фікстура може просити іншу фікстуру — як тест."""
    EVENTS.append("function: setup")
    yield f"дані поверх «{expensive}»"
    EVENTS.append("function: teardown")      # виконується, навіть якщо тест упав
```

??? question "Подумай: `test_first` і `test_second` обидва просять `per_test`. Скільки разів виконається підготовка `expensive`, а скільки — `per_test`?"
    `expensive` — один раз на весь файл (scope `module`), `per_test` — двічі, по разу на тест. pytest показує це сам, з ключем `--setup-show` — вивід нижче.

```text
$ pytest --setup-show -q tests/test_fixtures.py -k "first or second or tmp_path"
SETUP    S event_loop_policy
    SETUP    M expensive
        SETUP    F per_test (fixtures used: expensive)
        tests/test_fixtures.py::test_first (fixtures used: event_loop_policy, expensive, per_test) .
        TEARDOWN F per_test
        SETUP    F per_test (fixtures used: expensive)
        tests/test_fixtures.py::test_second (fixtures used: event_loop_policy, expensive, per_test) .
        TEARDOWN F per_test
SETUP    S tmp_path_factory
        SETUP    F tmp_path (fixtures used: tmp_path_factory)
        tests/test_fixtures.py::test_write_digest_to_tmp_path (fixtures used: event_loop_policy, request, tmp_path, tmp_path_factory) .
        TEARDOWN F tmp_path
    TEARDOWN M expensive
TEARDOWN S tmp_path_factory
TEARDOWN S event_loop_policy
3 passed, 5 deselected in 0.22s
```

Той самий прогін — покроково:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. test_first"]
        direction LR
        A1["SETUP M expensive"] --> A2["SETUP F per_test"] --> A3["тест"] --> A4["TEARDOWN F per_test"]
    end
    subgraph S2 ["2. test_second"]
        direction LR
        B1["expensive — та сама"] --> B2["SETUP F per_test"] --> B3["тест"] --> B4["TEARDOWN F per_test"]
    end
    subgraph S3 ["3. test_write_digest_to_tmp_path"]
        direction LR
        C1["SETUP F tmp_path<br>нова папка"] --> C2["тест"] --> C3["TEARDOWN F tmp_path"]
    end
    subgraph S4 ["4. кінець модуля"]
        direction LR
        D1["TEARDOWN M expensive"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,D1 warning
    class A2,A4,B2,B4,C1,C3 step
    class A3,B3,C2 success
    class B1 decision
```

- `S`, `M`, `F` — scope `session`, `module`, `function`. Відступ показує вкладеність: `function`-фікстури живуть усередині `module`, а ті — усередині `session`.
- `SETUP M expensive` один раз, `TEARDOWN M expensive` — лише після останнього тесту файлу.
- `event_loop_policy` — фікстура плагіна `pytest-asyncio`, яку він додає кожному тесту.
- `--setup-show` — перший інструмент, коли незрозуміло, хто, коли і скільки разів створює ресурс.

Шлях пошуку фікстури за іменем: спершу тестовий файл, потім `conftest.py` від папки тесту вгору до кореня, потім плагіни й вбудовані фікстури pytest. Перша знайдена перемагає ([нижче — перекриття](#conftest)).

## Scope: скільки живе фікстура { #scope }

У скрипті був вибір із двох крайнощів: глобальний об'єкт на всіх або новий у кожній перевірці. Scope дає проміжні варіанти:

| Scope | Створюється | Коли брати |
|---|---|---|
| `function` (за замовчуванням) | для кожного тесту | дані, змінювані об'єкти, сесія бази |
| `class` | раз на клас `Test*` | рідко |
| `module` | раз на файл | дорогий ресурс тільки для цього файлу: образ Docker, сервер |
| `package` | раз на пакет (папку з `__init__.py`) | рідко |
| `session` | раз на весь прогін | engine і схема бази, що будується довго |

У прикладі `engine` має scope `session` (таблиці створюються раз), а `db` — `function` (кожен тест у своїй транзакції, яку потім відкочують — [Тести з базою даних](test_databases.md#transaction-per-test)). Це типовий поділ: **дорогий незмінний ресурс — широкий scope, дані — вузький**.

??? question "Подумай: фікстура зі scope `session` просить фікстуру зі scope `function`. Що з цього вийде?"
    Нічого: pytest відмовиться. `session`-фікстура живе весь прогін, а `function`-фікстура мала б зникнути після першого ж тесту — і `session`-фікстура трималася б за вже прибраний об'єкт.

    ```python title="demos/test_fixture_errors.py (фрагмент)"
    @pytest.fixture(scope="session")
    def shared_outbox(mailer: FakeMailer) -> list[tuple[str, str, str]]:
        """session-фікстура просить function-фікстуру — pytest не дозволяє."""
        return mailer.outbox
    ```

    ```text
    ____________________ ERROR at setup of test_scope_mismatch _____________________
    ScopeMismatch: You tried to access the function scoped fixture mailer with a session scoped request object. Requesting fixture stack:
    demos/test_fixture_errors.py:17:  def shared_outbox(mailer: tests.fakes.FakeMailer) -> list[tuple[str, str, str]]
    Requested fixture:
    demos/test_fixture_errors.py:12:  def mailer() -> tests.fakes.FakeMailer
    ```

Правило залежностей: фікстура може просити лише фікстури **такого самого або ширшого** scope. `function` може просити `session` (як `db` просить `engine`), навпаки — `ScopeMismatch`.

### Пастка: змінюваний об'єкт у широкому scope { #scope-leak }

Широкий scope повертає нас у ту саму пастку, з якої почалася історія, — якщо об'єкт змінюваний:

```python title="demos/test_scope_leak.py"
@pytest.fixture(scope="module")
def mailer() -> FakeMailer:
    return FakeMailer()                               # один outbox на всі тести модуля


def test_first_digest(mailer: FakeMailer) -> None:
    send_digest(["olena@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["olena@example.com"]


def test_second_digest(mailer: FakeMailer) -> None:
    send_digest(["taras@example.com"], ["Новина"], mailer)
    assert mailer.sent_to() == ["taras@example.com"]
```

??? question "Подумай: це той самий код, що й у першій фікстурі, лише з `scope="module"`. Що покаже загальний прогін, а що — запуск лише другого тесту?"
    Загальний прогін — червоний другий тест, окремий запуск — зелений:

    ```text
    $ pytest -q demos/test_scope_leak.py
    E       AssertionError: assert ['olena@examp...@example.com'] == ['taras@example.com']
    E         
    E         At index 0 diff: 'olena@example.com' != 'taras@example.com'
    E         Left contains one more item: 'taras@example.com'
    1 failed, 1 passed in 0.36s
    $ pytest -q demos/test_scope_leak.py -k second
    1 passed, 1 deselected in 0.26s
    ```

    Це наш `SHARED` зі скрипта, лише записаний як фікстура. Scope `module` означає «один об'єкт на файл», тож другий тест бачить лист з першого.

Другий тест червоний у загальному прогоні і зелений окремо — головна ознака спільного стану. Те саме буває з глобальною змінною модуля, кешем `lru_cache`, `app.state` чи `app.dependency_overrides`, які не прибрали. Для змінюваних даних — scope `function`.

Глобальний стан підступний ще й тим, що той самий процес може зібрати модуль повторно — так роблять IDE і інструменти мутаційного тестування. Список подій `EVENTS` у [`tests/test_fixtures.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/testing/tests/test_fixtures.py) спершу не очищувався, і повторний прогін у `mutmut` падав з `assert 2 == 1`. Тепер фікстура `expensive` починає з `EVENTS.clear()`.

## `conftest.py`: де лежать фікстури { #conftest }

Фікстура в тестовому файлі доступна лише тестам цього файлу. Фікстури `client`, `db`, `mailer` потрібні в кількох файлах — копіювати їх у кожен означало б повернутися до копіпасти. Для цього є особливий файл:

- `conftest.py` pytest знаходить сам; **імпортувати його не треба** (і не можна: `from conftest import …` — ознака помилки в структурі).
- Фікстури з `conftest.py` діють на його папку і всі вкладені. Фікстура з тим самим іменем у вкладеному `conftest.py` або в самому тестовому файлі **перекриває** ширшу. Так `demos/test_first_fixture.py` має власну `mailer` з `print`, а `tests/conftest.py` — свою, без нього.
- Там же — хуки (`pytest_collection_modifyitems`, [маркери](pytest_basics.md#markers)) і налаштування, які мають статися до імпорту застосунку (змінні середовища).
- Допоміжні класи й функції без фікстур (`FakeMailer`, `make_raw`) краще тримати в звичайному модулі (`tests/fakes.py`, `tests/factories.py`) і імпортувати явно — так видно, звідки вони.

```text
tests/
├── conftest.py              ← engine, db, client, mailer, make_article — для всіх
├── unit/
│   └── conftest.py          ← лише для unit: тут немає бази й клієнта
└── integration/
    └── conftest.py          ← може перекрити client для integration
```

??? question "Подумай: у `tests/conftest.py` є фікстура `client`, а в `tests/integration/conftest.py` — інша `client`. Яку отримає тест з `tests/integration/test_crud.py`? А тест з `tests/unit/`?"
    Тест з `integration/` — ту, що в `integration/conftest.py`: pytest шукає від папки тесту вгору, і найближча перемагає. Тест з `unit/` — ту, що в `tests/conftest.py`: до `integration/conftest.py` він не має доступу, це сусідня гілка, а не шлях угору.

### `autouse` { #autouse }

`@pytest.fixture(autouse=True)` виконується для кожного тесту в області дії, навіть якщо тест її не просить. Корисно для прибирання глобального стану (`app.dependency_overrides.clear()`, `get_settings.cache_clear()`). Але неявне: читач тесту не бачить, що відбувається. Тому `autouse` — лише для прибирання, а не для підготовки даних.

## Фабрики: лише важливі поля { #factories }

Тестам потрібні новини, але кожному важливі різні поля. Одному — заголовок зі словом «бюджет», іншому — довге джерело, третьому — просто «будь-які три новини». Фікстура, що повертає готову новину, тут не підходить: усім тестам вона дасть одне й те саме. **Фабрика** — фікстура, що повертає **функцію** з розумними значеннями за замовчуванням:

```python title="tests/conftest.py (фрагмент)"
@pytest.fixture
def make_article(db: Session) -> Callable[..., Article]:
    """Фабрика: make_article(title="…") — у тесті видно лише поля, важливі для перевірки."""
    numbers = itertools.count(1)

    def factory(title: str | None = None, source: str = "rbc.ua") -> Article:
        return ArticleRepo(db).add(title or f"Новина номер {next(numbers)}", source)

    return factory
```

```python title="tests/test_fixtures.py (фрагмент)"
def test_factory_shows_only_what_matters(make_article: Callable[..., Article], db: Session) -> None:
    make_article()
    make_article(title="Уряд ухвалив бюджет")
    make_article()
    assert [a.title for a in ArticleRepo(db).search("бюджет")] == ["Уряд ухвалив бюджет"]
```

- Читач бачить лише те, що важливо для перевірки: один заголовок зі словом «бюджет» серед інших.
- Унікальні значення (`Новина номер 1`, `2`…) — з лічильника, а не з `random`: падіння відтворюється.
- Зміниться модель (нове обов'язкове поле) — правиш одну фабрику, а не сорок тестів.
- Фабрика-**фікстура** потрібна, коли їй треба інша фікстура (тут — сесія `db`). Фабрика, що лише будує словник чи об'єкт, — звичайна функція в модулі: так зроблено з `make_raw` у News Hub ([нижче](#news-hub)).

??? question "Подумай: чому в фабриці `itertools.count`, а не `random.randint` для унікальних заголовків?"
    Новини мають унікальний `slug`, тож заголовки мусять відрізнятися. `random` теж дав би різні, але щоразу **інші**: тест, що впав сьогодні на «Новина 4817», завтра отримає «Новина 211» і, можливо, пройде. Лічильник дає ту саму послідовність у кожному запуску, тож падіння відтворюється.

Для великих моделей є бібліотеки фабрик (factory_boy, polyfactory), але для кількох таблиць досить функції.

### Параметризована фікстура { #params }

`@pytest.fixture(params=["sqlite", "postgresql"])` створює фікстуру кілька разів, і кожен тест, що її просить, запускається для кожного значення (`request.param`). Це спосіб прогнати однакові тести на кількох реалізаціях. У прикладі замість цього обрано змінну середовища `TEST_DATABASE_URL`: друга база потрібна не завжди, а перемикач на весь прогін простіше пояснити CI.

## Вбудовані фікстури { #builtin }

Частину фікстур pytest дає готовими — саме для тих болів, які ми бачили в скрипті: тимчасова папка, змінні середовища, вивід.

| Фікстура | Scope | Що дає |
|---|---|---|
| `tmp_path` | function | нова порожня папка (`pathlib.Path`) для кожного тесту |
| `tmp_path_factory` | session | `mktemp("ім'я")` — папка для фікстур ширшого scope |
| `monkeypatch` | function | тимчасові `setattr`, `setenv`, `delenv`, `setitem`, `chdir`, `syspath_prepend` |
| `capsys` / `capfd` | function | перехоплений `stdout`/`stderr`: `capsys.readouterr().out` |
| `caplog` | function | записи `logging`: `caplog.records`, `caplog.text`, `caplog.set_level(...)` |
| `request` | — | інформація про тест: `request.param`, `request.node`, `request.addfinalizer` |

### `tmp_path` { #tmp-path }

У скрипті `check_file_with_cleanup` сам створював папку через `tempfile.mkdtemp()` і сам видаляв її в `finally`. З `tmp_path` лишається лише суть перевірки:

```python title="tests/test_fixtures.py (фрагмент)"
def test_write_digest_to_tmp_path(tmp_path: Path) -> None:
    path = tmp_path / "out" / "digest.txt"               # окрема папка для кожного тесту
    assert digest.write_digest(path, ["Перша", "Друга"]) == 2
    assert path.read_text(encoding="utf-8") == "Перша\nДруга\n"
```

Тест не пише у файли проєкту й не заважає сусідам.

??? question "Подумай: `tmp_path` після тесту pytest не видаляє одразу. Навіщо?"
    Щоб після падіння можна було зазирнути у файли, які залишив тест. pytest зберігає папки трьох останніх прогонів у системній тимчасовій папці (`/tmp/pytest-of-<user>/`), а старіші видаляє сам. Тести від цього не страждають: кожен однаково отримує **нову порожню** папку.

### `monkeypatch` { #monkeypatch }

Це вбудована версія нашої саморобної `smtp_host` — і не лише для змінних середовища:

```python title="tests/test_fixtures.py (фрагмент)"
def test_env_via_monkeypatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "mail.test")
    monkeypatch.delenv("SMTP_PORT", raising=False)
    mailer = SmtpMailer()
    assert (mailer.host, mailer.port) == ("mail.test", 2525)


def test_env_is_restored_after_monkeypatch() -> None:
    assert SmtpMailer().host != "mail.test"             # попередній тест нічого не залишив
```

Другий тест — це наш `check_default_host`, який у скрипті падав. Тут він зелений у будь-якому порядку: після тесту `monkeypatch` повертає все як було — змінні, атрибути, `sys.path`, поточну папку.

??? question "Подумай: модуль на рівні імпорту робить `HOST = os.getenv("SMTP_HOST", "127.0.0.1")`. Тест викликає `monkeypatch.setenv("SMTP_HOST", "mail.test")`. Яке значення буде в `HOST`?"
    `"127.0.0.1"` — старе. Рядок `HOST = os.getenv(...)` виконався один раз, коли модуль імпортували, ще до тесту. `setenv` змінює середовище, але не перевиконує код модуля. Тому `SmtpMailer` у прикладі читає `SMTP_HOST` у `__init__`, тобто при кожному створенні, — і `setenv` діє.

Дві речі, які `monkeypatch` **не** зробить:

- **не змінить уже прочитане значення.** Якби модуль прочитав змінну при імпорті, `setenv` у тесті запізнився б — довелося б патчити саму константу (`monkeypatch.setattr(mail, "HOST", ...)`). Так само `DATABASE_URL` у `newsapp/api.py` читається при імпорті, тому тести підміняють не змінну, а залежність `get_db`.
- **не замінить ім'я в модулі, який уже зробив `from x import f`** — це правило [patch where used](test_doubles.md#where-to-patch).

`monkeypatch.setattr(обʼєкт, "ім'я", значення)` і `unittest.mock.patch` вирішують одну задачу. `monkeypatch` простіший і прибирає сам; `mock.patch` ще й дає мок, що записує виклики ([Mock, stub і fake](test_doubles.md)).

### `capsys` і `caplog` { #capsys }

```python
def test_capsys_captures_print(capsys: pytest.CaptureFixture[str]) -> None:
    print("надіслано 2 листи")
    assert capsys.readouterr().out == "надіслано 2 листи\n"
```

Для журналів — `caplog`: `with caplog.at_level(logging.WARNING): ...`, потім `assert "таймаут" in caplog.text`. Так перевіряють, що помилка не лише оброблена, а й записана в журнал, і що в журнал **не** потрапив секрет.

## У News Hub { #news-hub }

- **Ланцюг фікстур клієнта.** У [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/conftest.py) `anon` піднімає тестову базу, `FakeLLM` і чистий Redis, а `client(anon)` лише додає токен адміна: `anon.headers.update(admin_headers())`. Тести без прав просять `anon`, тести адміна — `client`; обидва — той самий застосунок. Спільна підготовка — в класі `TestDatabase` ([крок 5, «спільна `TestDatabase`»](../tutorials/05_api_testing/async_client.md#test-database)).
- **Налаштування до імпорту.** Той самий `conftest.py` задає `os.environ["REDIS_URL"]`, `JWT_SECRET`, `ADMIN_PASSWORD_HASH` **на рівні модуля, до** `from news_hub...`, бо застосунок читає їх при імпорті. Хеш пароля — `hash_password(ADMIN_PASSWORD, rounds=4)`: 4 раунди bcrypt замість 12 — щоб тести не витрачали секунди на кожен вхід.
- **Фабрика-функція і фікстура-фабрика.** `make_raw(**overrides)` у [`tests/factories.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/factories.py) — звичайна функція, їй не потрібна база ([крок 5, «фабрика тестових даних»](../tutorials/05_api_testing/html_fixtures.md#factory)); `html("demo_newsline")` у [`tests/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/conftest.py) — фікстура, що повертає функцію читання збереженої сторінки ([крок 5, «розмітка у файлах»](../tutorials/05_api_testing/html_fixtures.md#fixture-files)).
- **`scope="module"` і `tmp_path_factory`.** Образ Docker збирається раз на модуль: фікстура `image` копіює проєкт у `tmp_path_factory.mktemp("context")`, збирає образ і після `yield` видаляє його (`docker rmi`) — [`tests/docker/test_image.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/docker/test_image.py).
- **`monkeypatch.setenv`** — тести webhook Telegram задають `BOT_TOKEN`, `TELEGRAM_API_URL`, `TELEGRAM_WEBHOOK_URL` перед запуском lifespan ([`tests/integration/test_telegram_webhook.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/tests/integration/test_telegram_webhook.py)); **`monkeypatch.setattr`** — справжній `get_db` з підміненою фабрикою сесій ([крок 5, «Справжній `get_db`»](../tutorials/05_api_testing/coverage.md#real-get-db)).
- **Async-фікстури** (`@pytest_asyncio.fixture`: `aclient`, `twin`, `telegram`) і `asyncio_default_fixture_loop_scope = function` у `pytest.ini`: кожна async-фікстура отримує цикл подій свого тесту ([крок 5, «маркери оголошено в `pytest.ini`»](../tutorials/05_api_testing/test_layers.md#pytest-ini)).
- **Фікстура `client` у кроці 1** ставить підміну **до** `with TestClient(app)` і прибирає її після `yield` ([крок 1, «підміна в тестах»](../tutorials/01_fastapi_basics/depends_and_lifespan.md#tests)): кожен `with` — новий старт застосунку і нове порожнє сховище з lifespan-залежності `get_store`.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| змінюваний об'єкт у `scope="module"`/`"session"` | тести залежать від порядку; окремо зелені, разом червоні | дані — `function`; широкий scope — лише для незмінного |
| прибирання не через `yield`/`finally` | після падіння тесту ресурс лишається | код після `yield` або `request.addfinalizer` |
| `from conftest import client` | подвійний імпорт, фікстури дублюються | фікстура за іменем параметра; допоміжне — в окремому модулі |
| `session`-фікстура просить `function`-фікстуру | `ScopeMismatch` | вирівняй scope або винеси спільне в ширшу фікстуру |
| `monkeypatch.setenv` для значення, прочитаного при імпорті | підміна не діє | читати при виклику, або підмінити константу чи залежність |
| `app.dependency_overrides` без `clear()` | підміна живе в наступних тестах | `yield` + `clear()` у фікстурі |
| `random` у фабриці | падіння не відтворюється | лічильник або фіксоване зерно |
| `autouse` для підготовки даних | тест «магічно» має дані, яких не видно | явна фікстура в параметрах |

## Налагодження { #debugging }

- **Хто створює ресурс і скільки разів** — `pytest --setup-show`. Видно scope кожної фікстури (`S`/`M`/`F`) і порядок прибирання.
- **Які фікстури доступні тут** — `pytest --fixtures tests/test_api.py` (з `-v` — ще й файл, де кожна визначена); `pytest --fixtures-per-test` — що отримав кожен тест.
- **Тест падає лише разом з іншими.** Запусти пару: `pytest tests/test_a.py::test_x tests/test_b.py::test_y`. Шукай спільний стан: широкий scope, глобальні змінні, `app.state`, кеші, не прибрані підміни.
- **Помилка у фікстурі** звітується як `ERROR at setup of test_…` (не `FAILED`), а помилка прибирання — `ERROR at teardown of test_…`, навіть якщо сам тест пройшов ([вище](#fixture-errors)).
- **Не видно `print` з фікстури** — `pytest -s`, як у [першому прикладі](#basics).

## Перевір себе { #questions }

1. Чому `check_default_host` у простому скрипті то зелена, то червона, хоча її код не змінювався?
2. Як pytest вирішує, яку фікстуру передати в тест?
3. Тест просить і `client`, і `mailer`, а `client` теж просить `mailer`. Скільки об'єктів `FakeMailer` буде створено?
4. Що виконається, якщо тест упав: код до `yield`, після `yield`, обидва?
5. Чим `E` у звіті відрізняється від `F`?
6. Чому `test_second_digest` червоний у загальному прогоні й зелений окремо?
7. Чому `engine` у прикладі має scope `session`, а `db` — `function`?
8. Коли фабрика має бути фікстурою, а коли — звичайною функцією?
9. Чому `monkeypatch.setenv` не допоможе, якщо модуль читає змінну при імпорті?
10. Як побачити порядок створення і прибирання фікстур?

??? success "Відповіді"

    1. Вона читає спільний стан — змінні середовища процесу. Якщо перед нею виконалась `check_smtp_host`, яка змінила `SMTP_HOST` і не повернула, перевірка бачить `mail.test`.
    2. За іменем параметра тестової функції; шукає у файлі тесту, потім у `conftest.py` від папки тесту вгору, потім у плагінах і вбудованих.
    3. Один: у межах тесту кожна фікстура створюється раз, і тест отримує той самий об'єкт, що й `client`.
    4. До `yield` — перед тестом; після `yield` — після тесту, навіть якщо тест упав. Не виконається прибирання лише тоді, коли впала сама фікстура до `yield`.
    5. `F` — тест виконався, і перевірка знайшла помилку. `E` — зламалась підготовка або прибирання (фікстура), тест не почався чи не завершився чисто.
    6. Фікстура `mailer` має scope `module`: другий тест бачить лист з першого. Окремо першого тесту немає — і листа теж.
    7. Створити таблиці — дорого, і вони не змінюються; дані — змінювані, тому кожен тест у своїй транзакції, яку відкочують.
    8. Фікстурою — коли фабриці потрібна інша фікстура (сесія бази); інакше досить функції в модулі.
    9. Значення вже прочитане й збережене в константі модуля; зміна змінної середовища його не оновить.
    10. `pytest --setup-show`.

## Що далі { #next }

[Mock у Python: patch, side_effect і чим fake кращий](test_doubles.md) — що робити з поштою, мережею і часом, яких у тесті бути не повинно.

**Джерела:** pytest — [About fixtures](https://docs.pytest.org/en/stable/explanation/fixtures.html), [How to use fixtures](https://docs.pytest.org/en/stable/how-to/fixtures.html) (розділи «Fixture scopes», «Teardown/Cleanup», «Factories as fixtures», «Parametrizing fixtures», «Overriding fixtures on various levels»), [How to use temporary directories and files](https://docs.pytest.org/en/stable/how-to/tmp_path.html), [How to monkeypatch/mock modules and environments](https://docs.pytest.org/en/stable/how-to/monkeypatch.html), [How to capture stdout/stderr output](https://docs.pytest.org/en/stable/how-to/capture-stdout-stderr.html), [How to manage logging](https://docs.pytest.org/en/stable/how-to/logging.html); [pytest-asyncio](https://pytest-asyncio.readthedocs.io/); Django-книга — [тестові дані й фікстури](https://nikoriak.dev/notes_chat_app/08_testing_and_quality/test_data_and_fixtures_full/).
