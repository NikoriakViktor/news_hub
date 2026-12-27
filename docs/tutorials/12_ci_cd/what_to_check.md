---
title: "GitHub Actions pytest: версії Python, PostgreSQL, аудит"
description: "Які перевірки додати в GitHub Actions для Python: pytest на кількох версіях, PostgreSQL у services, мінімальні версії, alembic check, pip-audit і gitleaks."
---

# GitHub Actions pytest: версії Python, PostgreSQL, аудит

**Коротко.** Почни з `pytest` на найстарішій і найновішій версіях Python через `matrix`. Потім додай справжню базу в `services`, `alembic check` для забутих міграцій, `pip-audit` для вразливих бібліотек і gitleaks для секретів. Кожну перевірку один раз зламай навмисно, щоб побачити її червоною.

> Крок 12 · розділ 2 з 4. Код: [`.github/workflows/news_hub.yml`](https://github.com/NikoriakViktor/news_hub/blob/main/.github/workflows/news_hub.yml) (jobs `tests`, `min-versions`, `postgres`, `types`, `supply-chain`, `docker`), [`scripts/smoke.sh`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/scripts/smoke.sh), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.txt), [`requirements.lock`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/12_ci_cd/requirements.lock), [`.gitleaks.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/.gitleaks.toml).
> Теорія: [Частина VII. Тестування API](../../07_testing/README.md), [Частина X. Docker, Compose і CI/CD](../../10_docker_and_ci/README.md).

> **Що ти винесеш з цього розділу.** Ти перетвориш кожну обіцянку проєкту («Python 3.11+», «`fastapi>=0.166`», «працює на PostgreSQL», «в образі немає вразливостей») на окремий job, який її перевіряє. Для кожного job ти побачиш дві речі: що він зелений на правильному коді і що він **червоний**, коли обіцянку зламати. Бо перевірка, яку ніхто не бачив червоною, може не перевіряти нічого.

## Задача { #task }

Локально `pytest -q` проходить: 609 тестів на SQLite у пам'яті й fakeredis, на тому Python і тих версіях пакетів, що стоять у тебе. Але `news_hub` обіцяє більше:

- `CLAUDE.md` кроку: «Python 3.11+»;
- `requirements.txt`: `fastapi>=0.166`, `pydantic>=2.14`, `sqlalchemy[asyncio]>=2.1.10`, `PyJWT>=2.6`… — «працює з цими версіями й новішими»;
- у продакшні — PostgreSQL і справжній Redis, схема бази — з міграцій Alembic, а не з `create_all`;
- в образі — саме ті пакети, які перевірили, без відомих вразливостей; у git — жодного справжнього секрету, навіть у старих комітах;
- користувач бачить не функції, а зібраний образ за nginx.

??? question "Подумай: «у мене все працює». Скільки з п'яти обіцянок вище перевіряє твій локальний `pytest -q`?"
    Чесно — жодної повністю. Він перевіряє код на **одному** Python (твоєму), з **найновішими** пакетами (які ти поставив), на **SQLite** і **fakeredis**, без образу і без nginx. Він не знає, що в історії git, і не питає базу вразливостей. Кожна з цих обіцянок потребує окремої перевірки в окремому середовищі.

Кожну обіцянку має перевіряти окремий job.

## Ідея: техогляд, а не «заводиться» { #idea }

Машина заводиться у твоєму гаражі — це ще не техогляд. На техогляді перевіряють те, чого з водійського сидіння не видно: гальма на мокрій дорозі, фари в темряві, вихлоп на стенді, номер кузова в реєстрі. Кожен пункт — окремий стенд, і кожен стенд хоч раз мав показати «не пройшла», інакше невідомо, чи він узагалі щось вимірює.

У CI:

- **matrix** — та сама машина на різних дорогах (Python 3.11 і 3.13);
- **`min-versions`** — на найдешевшому пальному, яке дозволяє інструкція (найменші версії з `requirements.txt`);
- **`postgres`** — справжня дорога замість тренажера (PostgreSQL і Redis замість SQLite і fakeredis);
- **`types`** — перевірка креслень (`mypy --strict`);
- **`docker` + smoke** — пробна поїздка всією машиною (образ і стек через nginx);
- **`supply-chain`** — звірка деталей з реєстром відкликаних (lock, вразливості, секрети в історії).

## Тести без списку { #test-list }

Workflow Django-книги ([розділ 1](triggers.md#start)) перелічує модулі тестів руками: `manage.py test notes_app.tests.test_models notes_app.tests.test_services …`. Новий файл тестів не потрапить у CI, поки хтось не згадає дописати його в список, — і CI мовчки його не запускатиме. А `coverage run manage.py test …` одразу після цього — **другий** повний прогін тих самих тестів: удвічі довше, нового знання не дає.

??? question "Подумай: ти додав файл `tests/unit/test_digest.py` з п'ятьма тестами, а workflow перелічує модулі руками. Що покаже CI?"
    Зелену галочку — і жодного запуску твоїх тестів. Список у workflow про новий файл не знає. Ти бачиш «усе пройшло» і віриш, що нові тести теж. Найгірше — коли такий тест мав би впасти.

У `news_hub.yml` тести знаходить сам pytest (`testpaths = tests` у `pytest.ini`), списку немає:

```yaml title="news_hub.yml → job tests"
      - run: pip install -r requirements-dev.txt
      - run: pytest -m unit -q        # швидкі — першими: падають за секунди
      - run: pytest -q                # усі: SQLite у пам'яті + fakeredis + двійник Telegram + FakeLLM
```

Тут unit-тести справді йдуть двічі, але свідомо: 321 швидкий тест (у локальному запуску — 7–13 с) падає раніше, ніж стартують інтеграційні, і перша причина видна в журналі одразу. Як це виглядає, ти бачив у [`ci_by_hand.py --break`](triggers.md#plain-python): `3 failed` за 9 секунд, і повний прогін на хвилину навіть не починався. Покриття, коли потрібне, — одним прогоном (`pytest --cov=news_hub`), а не окремим повторним.

## Карта jobs { #jobs }

| Job (назва в PR) | Що робить | Що ловить |
|---|---|---|
| `pytest · Python 3.11` / `pytest · Python 3.13` (matrix) | `pytest -m unit`, потім `pytest` | код, що працює лише на новому (або лише на старому) Python, і пакети, що для різних Python ставляться різних версій |
| `pytest · мінімальні версії (Python 3.11)` | `uv pip install --resolution lowest-direct`, `pytest` | неправдиві нижні межі в `requirements.txt` |
| `pytest і Alembic · PostgreSQL 16 + Redis 7` | `alembic upgrade head`, `alembic check`, `pytest` | відмінності SQLite і PostgreSQL, fakeredis і Redis; змінену модель без міграції |
| `mypy --strict` | `mypy --strict news_hub` | помилки типів |
| `залежності й секрети` (`supply-chain`) | lock відповідає `requirements.txt`; `pip-audit` по lock; gitleaks по всій історії git | застарілий lock, пакет з відомою вразливістю, секрет у коміті ([нижче](#supply-chain)) |
| `образ і smoke-тест Compose` | `pytest -m docker`, `make_env.py`, `smoke.sh` | зібрана система не працює: образ (крок 10) і стек через nginx (крок 11) |
| `публікація образу в ghcr.io` | лише push у `main` | — (це CD, [розділ 4](permissions_and_publish.md#publish)) |

## Дві версії Python { #matrix }

```yaml title="news_hub.yml → job tests"
    strategy:
      fail-fast: false               # впала 3.11 — все одно дізнатися, що з 3.13
      matrix:
        python: ["3.11", "3.13"]
    steps:
      - uses: actions/checkout@v5
      - uses: actions/setup-python@v6
        with:
          python-version: ${{ matrix.python }}
          cache: pip
          cache-dependency-path: ${{ env.PROJECT }}/requirements*.txt
```

Один job — два запуски: `3.11` — найстаріша версія, яку обіцяє проєкт, `3.13` — найновіша. Образ працює на третій, `python:3.12-slim` (`Dockerfile`), і його перевіряє окремий job `docker`.

??? question "Подумай: навіщо `fail-fast: false`? Якщо 3.11 упала, PR однаково не зіллють."
    Щоб знати, **де саме** проблема. З `fail-fast: true` (за замовчуванням) падіння 3.11 скасувало б 3.13 — і ти не знав би, чи зламано на обох версіях (помилка в коді), чи лише на старій (несумісність з Python 3.11). Це різні виправлення.

Matrix перевіряє не лише синтаксис мови. Той самий `pip install -r requirements-dev.txt` на різних Python може поставити **різні** пакети: пакет, що вимагає новішого Python, на старому тихо замінюється своєю старшою гілкою. Локальний запуск 2026-12-16 (Linux-копія кроку, `uv`):

| | Python 3.11.17 | Python 3.13.17 |
|---|---|---|
| `fastapi`, `pydantic`, `sqlalchemy` | 0.168.1, 2.14.4, 2.1.10 | 0.168.1, 2.14.4, 2.1.10 |
| `uvicorn`, `aiogram` | 0.58.0, 3.34.0 | 0.58.0, 3.34.0 |
| `pytest -m unit -q` | 321 passed, 296 deselected in 6.49s | 321 passed, 296 deselected in 6.29s |
| `pytest -q` | **зависає** (див. нижче) | 609 passed, 8 deselected in 40.14s |

Зараз версії збігаються. Раніше матриця починалася з 3.10, і там вони розходилися: SQLAlchemy 2.1 (`Requires-Python: >=3.11`) на 3.10 тихо ставала гілкою 2.0. Потім Python 3.10 перестали підтримувати FastAPI (з 0.162.6), uvicorn (з 0.55) і Pydantic-екосистема почала вимагати новіших версій. Тримати 3.10 означало б ніколи не отримати `max_body_size` (FastAPI 0.164) і виправлення безпеки SQLAlchemy 2.1.10. Тому найстаріший Python тепер 3.11, а нижні межі в `requirements.txt` підняті до цих версій.

!!! warning "Що matrix знайшла саме зараз: Python 3.11 і найновіші пакети"
    Повний прогін на Python 3.11.17 з найновішими пакетами (aiogram 3.34.0, aiohttp 3.14.5, pytest 9.2.0,
    pytest-asyncio 1.5.0) у локальній перевірці **не завершився**: він зупиняється на одному тесті й чекає вічно.

    ```text
    $ timeout 30 pytest -q tests/integration/test_telegram_webhook.py::test_wrong_token_does_not_stop_api; echo "код: $?"
    Terminated
    код: 124
    $ pytest -q tests/integration/test_telegram_webhook.py --deselect …::test_wrong_token_does_not_stop_api
    9 passed, 1 deselected in 1.66s
    ```

    На Python 3.13 з тими самими версіями цей тест проходить, і на 3.11 з **найменшими** версіями (job `min-versions`, нижче)
    — теж. Тобто зависання з'являється лише в поєднанні «старий Python + нові пакети» — саме те, для чого існує matrix.
    У CI job `pytest · Python 3.11` чекав би до `timeout-minutes: 15` і став би червоним за тайм-аутом
    ([розділ 3](order_and_parallel.md#waves)). Код кроку для цієї сторінки не змінювався; причину ще треба знайти
    (тест виходить з `lifespan` бота з неправильним токеном, і на 3.11 щось у завершенні не повертає керування).

## Мінімальні версії { #min-versions }

`requirements.txt` обіцяє `fastapi>=0.166` — «працює з 0.166 і новішими». Але CI, як і ти, ставить **найновіші** версії, тож нижню межу ніхто ніколи не перевіряє. Вона правдива в день, коли її записали, а потім код починає користуватися новішим API — і межа тихо бреше.

??? question "Подумай: хто постраждає від неправдивої нижньої межі, якщо ні ти, ні CI її ніколи не ставите?"
    Той, у кого вже стоїть старша версія: інший проєкт у тому самому середовищі, дистрибутив з пакетами з репозиторію, колега з віртуальним середовищем річної давності. `pip install` бачить, що `PyJWT 2.4` задовольняє `>=2.4`, нічого не оновлює — і код ламається в нього, а не в тебе.

[`uv`](https://docs.astral.sh/uv/) уміє поставити саме найменші дозволені версії:

```yaml title="news_hub.yml → job min-versions"
  min-versions:
    name: pytest · мінімальні версії (Python 3.11)
    runs-on: ubuntu-latest
    timeout-minutes: 15
    steps:
      - uses: actions/checkout@v5
      - uses: astral-sh/setup-uv@v6
      # lowest-direct: кожна залежність з requirements.txt — найменша дозволена версія (>=…).
      # Так перевіряється, що нижні межі в requirements.txt правдиві, а не лише «зараз працює з найновішими».
      - run: uv venv --python 3.11 .venv
      - run: uv pip install --resolution lowest-direct -r requirements-dev.txt
      - run: .venv/bin/pytest -q
```

`lowest-direct` — найменші версії **прямих** залежностей (тих, що в `requirements*.txt`); їхні власні залежності — найновіші сумісні. Python — теж найстаріший, 3.11.

### Результат: межі правдиві { #min-versions-result }

Ті самі команди локально (2026-12-16):

```text
$ uv venv --python 3.11 .venv
$ uv pip install --resolution lowest-direct -r requirements-dev.txt
 + aiogram==3.32.0
 + aiohttp==3.10.10
 + alembic==1.13.0
 + anthropic==2.19.0
 + bcrypt==4.0.0
 + fakeredis==2.26.0
 + fastapi==0.166.0
 + google-genai==1.39.0
 + httpx==0.28.1
 + mypy==1.10.0
 + pydantic==2.14.0
 + pyjwt==2.6.0
 + pytest==8.2.0
 + redis==5.0.1
 + sqlalchemy==2.1.10
 + starlette==1.10.0
 + uvicorn==0.30.0
$ .venv/bin/pytest -q
609 passed, 8 deselected, 1 warning in 48.24s
```

(Вибрано рядки прямих залежностей; `pytest` — 8.2.0, а не 8.0: такої вимагає `pytest-asyncio` 0.24. Межа `aiogram>=3.32` — теж з такого прогону: `aiogram` до 3.31 включно вимагає `pydantic<2.14`, і з `pydantic>=2.14` `uv` однаково ставить 3.32 — межа 3.15 обіцяла б те, чого не буває. Одне попередження — ``PydanticDeprecatedSince212`` у `google/genai/types.py` версії 1.39: стара бібліотека користується API, застарілим у Pydantic 2.12; тести це не валить.)

### Результат: межа бреше { #min-versions-broken }

Чи ловить job справжню проблему? У коментарі біля `PyJWT` у `requirements.txt` дві версії: 2.4 — «виправлено підміну алгоритму», 2.6 — «відхиляє токен з майбутнього». Знизимо в копії кроку межу до `PyJWT>=2.4` — на вигляд безпечно, критичне виправлення ж є:

```text
$ uv pip install --resolution lowest-direct -r requirements-dev.txt     # у новому .venv
 + fastapi==0.166.0
 + pyjwt==2.4.0
$ .venv/bin/pytest -q
…
FAILED tests/unit/test_security.py::test_clock_skew_is_tolerated_but_limited
1 failed, 608 passed, 8 deselected, 1 warning in 51.59s
```

```text
    def test_clock_skew_is_tolerated_but_limited() -> None:
        """Годинник того, хто підписав, трохи попереду (інший контейнер, WSL) — токен приймаємо; далеко попереду — ні."""
        soon = create_access_token(SETTINGS, "admin", now=datetime.now(timezone.utc) + timedelta(seconds=3))
        assert decode_token(SETTINGS, soon)["sub"] == "admin"
        future = create_access_token(SETTINGS, "admin", now=datetime.now(timezone.utc) + timedelta(minutes=5))
>       with pytest.raises(jwt.ImmatureSignatureError):
E       Failed: DID NOT RAISE <class 'jwt.exceptions.ImmatureSignatureError'>
```

PyJWT 2.4 приймає токен, виданий «через 5 хвилин» (поле `iat` у майбутньому), — перевірку `iat` додано пізніше. Звичайні jobs із `>=2.4` лишилися б зеленими: вони ставлять найновішу PyJWT. Червоним став би лише `min-versions`. Тому в `CLAUDE.md` кроку правило: «Нижня межа в `requirements.txt` — справжня: CI ставить саме її. Підняв API залежності — підніми межу».

??? question "Подумай: а якщо знизити межу FastAPI до `fastapi>=0.163` (`max_body_size` з'явився в 0.164)? Що покаже `min-versions`?"
    Перевірка: `uv` однаково поставив `fastapi==0.166.0`, і `609 passed, 8 deselected`. Причина — `requirements-dev.txt`: там `fastapi[standard]>=0.166` (для команди `fastapi dev`), і найменша версія, що задовольняє **обидві** межі, — 0.166. Job ставить `requirements-dev.txt`, тож межу FastAPI в `requirements.txt` він більше не перевіряє окремо — її «прикриває» dev-файл.

    Для образу це не страшно: він ставить `requirements.lock` (нижче), а там FastAPI новіша. Але висновок загальний: `lowest-direct` перевіряє найменшу версію, **яку справді можна поставити з усіх файлів разом**. Якщо одна й та сама залежність записана у двох файлах з різними межами, правдивість нижчої межі перевіряти нікому.

## PostgreSQL і Redis у `services` { #postgres }

Тести за замовчуванням — на SQLite у пам'яті й fakeredis: швидко, без серверів. Але продакшн — PostgreSQL і Redis, і різниця реальна: типи й обмеження бази, транзакції, а fakeredis не віддає керування циклу подій — одночасних запитів на ньому не буває, тож гонку в rate limit він не покаже (`tests/integration/test_async_api.py`). Тому один job піднімає справжні сервери:

```yaml title="news_hub.yml → job postgres"
    services:
      postgres:
        image: postgres:16-alpine
        env:
          POSTGRES_DB: news_hub_test
          POSTGRES_USER: news
          POSTGRES_PASSWORD: news         # одноразова база CI, живе хвилини; не секрет
        ports: ["5432:5432"]
        options: >-
          --health-cmd pg_isready
          --health-interval 5s
          --health-timeout 5s
          --health-retries 10
      redis:
        image: redis:7-alpine
        ports: ["6379:6379"]
        options: >-
          --health-cmd "redis-cli ping"
          --health-interval 5s
          --health-timeout 3s
          --health-retries 10
    env:
      TEST_DATABASE_URL: postgresql+asyncpg://news:news@localhost:5432/news_hub_test
      TEST_REDIS_URL: redis://localhost:6379/15
      DATABASE_URL: postgresql+asyncpg://news:news@localhost:5432/news_hub_test
```

- `options: --health-cmd …` — GitHub чекає, поки контейнер стане `healthy`, і лише тоді починає кроки job. Без цього перший тест міг би постукати в базу, яка ще стартує. Це те саме правило, що `condition: service_healthy` у Compose ([крок 11](../11_compose_deploy/startup_order.md#change)).
- `TEST_DATABASE_URL` і `TEST_REDIS_URL` читає `tests/integration/conftest.py` (крок 5): без них — SQLite і fakeredis. Redis-база 15 очищується перед кожним тестом.
- `DATABASE_URL` — для Alembic: `migrations/env.py` бере адресу з `news_hub.db.DATABASE_URL` (крок 3).

??? question "Подумай: пароль `news` записано у workflow відкритим текстом. Чому тут це нормально, а в `.env` кроку 11 — ні?"
    Ця база живе кілька хвилин на одноразовій машині CI, не має портів в інтернет і даних, які варто красти, і знищується разом з машиною. Пароль тут нічого не захищає — він лише потрібен, бо образ PostgreSQL без нього не стартує. Пароль продакшн-бази захищає справжні дані, тому живе лише в `.env` на сервері.

### `alembic check`: модель без міграції { #alembic-check }

```yaml
      - name: міграції на чистій базі й перевірка, що моделі збігаються з міграціями
        run: |
          alembic upgrade head
          alembic check
      - run: pytest -q
```

`alembic upgrade head` на чистій базі перевіряє, що всі міграції 0001–0010 проходять по черзі. `alembic check` порівнює схему після міграцій з моделями в `tables.py`: якщо в моделі є те, чого міграції не створюють, — помилка.

Локально з PostgreSQL 16 і Redis 7 у контейнерах (рядки `Context impl`, `setting up autogenerate plugin` і `Detected sequence …` прибрано):

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, news table — таблиця новин агрегатора (крок 3)
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, llm analysis — колонки аналізу LLM у таблиці news (крок 7)
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, sources — RSS-джерела, які додає адмін (крок 8)
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, subscriptions — підписки чатів Telegram на ключові слова (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0004 -> 0005, chat_settings — ранковий дайджест чатів Telegram (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0005 -> 0006, topics — підписка на тему своїми словами (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0006 -> 0007, news.event_id — одна подія з різних джерел (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0007 -> 0008, news.search_text і news.original_title — пошук без регістру кирилиці, світові стрічки (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0008 -> 0009, news.lead і news.brief — короткий опис новини в стрічці (крок 9)
INFO  [alembic.runtime.migration] Running upgrade 0009 -> 0010, analytics_days — підсумки «📊 Аналітики» за минулі дні (крок 9)
$ alembic check
No new upgrade operations detected.
$ pytest -q
609 passed, 8 deselected in 89.49s (0:01:29)
```

А тепер «забули міграцію»: у копії кроку додаємо в `NewsRow` колонку й не пишемо міграції.

```python title="news_hub/tables.py (зміна в копії)"
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    author: Mapped[str | None] = mapped_column(String(100))      # нова колонка, міграції немає
```

??? question "Подумай: колонки немає в жодній міграції. Скільки з 609 тестів упаде?"
    Жоден — вивід нижче. Тестові бази створюються не міграціями, а з моделей, тож колонка в них з'являється сама.

```text
$ pytest -q                                   # SQLite у пам'яті, як за замовчуванням
609 passed, 8 deselected in 42.65s
$ alembic upgrade head && alembic check       # чиста PostgreSQL 16
INFO  [alembic.autogenerate.compare.tables] Detected added column 'news.author'
ERROR [alembic.util.messaging] New upgrade operations detected: [('add_column', None, 'news', Column('author', String(length=100), table=<news>))]
FAILED: New upgrade operations detected: [('add_column', None, 'news', Column('author', String(length=100), table=<news>))]
$ echo $?
255
```

Усі 609 тестів зелені: тестові бази створюються з моделей (`Base.metadata.create_all`), тож колонка в них є. У продакшні ж схему робить `migrate` (крок 11) — і першої ж вставки з `author` база не зрозуміє. Цю помилку бачить лише `alembic check`. Виправлення — `alembic revision --autogenerate -m "…"` і перечитати міграцію очима (`CLAUDE.md` кроку).

## `mypy --strict` { #types }

```yaml title="news_hub.yml → job types"
      - run: pip install -r requirements-dev.txt
      - run: mypy --strict news_hub
```

```text
$ mypy --strict news_hub
Success: no issues found in 43 source files
```

Окремий job, а не крок у `tests`: помилка типів і падіння тесту — різні причини, і в PR їх видно окремими рядками. До того ж mypy — найповільніша з локальних перевірок: у [`ci_by_hand.py`](triggers.md#plain-python) з `--no-incremental` вона йшла 188 с проти 68 с усіх тестів. Окремим job вона йде паралельно з тестами, а не після них ([розділ 3](order_and_parallel.md#waves)).

## Образ і smoke-тест стеку { #smoke }

Тести перевіряють код. Але користувач бачить зібрану систему: образ, Compose, nginx, міграції, справжню PostgreSQL. Job `docker` перевіряє саме її:

```yaml title="news_hub.yml → job docker"
  docker:
    name: образ і smoke-тест Compose
    needs: tests                     # образ збираємо, лише коли код пройшов тести
    ...
      - run: pip install -r requirements-dev.txt
      - name: тести образу (крок 10)
        run: pytest -m docker -q
      - name: .env для smoke — випадкові секрети, пароль адміна замасковано в журналі
        run: |
          password="$(openssl rand -hex 16)"
          echo "::add-mask::$password"
          echo "ADMIN_PASSWORD=$password" >> "$GITHUB_ENV"
          ADMIN_PASSWORD="$password" HTTP_PORT=8080 python scripts/make_env.py
      - name: smoke — увесь стек через nginx (крок 11)
        run: ./scripts/smoke.sh
```

1. **`pytest -m docker`** — 6 тестів образу з кроку 10: у ньому немає `.env`, `tests`, кешів, dev-залежностей; користувач `10001`, код належить root, том `/data` — користувачу; HEALTHCHECK стає `healthy`; `docker stop` завершується вчасно; `alembic upgrade head` працює на томі. Локально: `6 passed, 611 deselected in 36.75s`.
2. **`scripts/make_env.py`** — `.env` з `.env.example`: випадкові `POSTGRES_PASSWORD` і `JWT_SECRET`, bcrypt-хеш пароля адміна, `HTTP_PORT`. Значення — в одинарних лапках (у хеші є `$`, крок 11). Існуючий `.env` не перезаписує. Як тут обходяться з паролем — [розділ 4](permissions_and_publish.md#secrets).
3. **`scripts/smoke.sh`** — піднімає стек і проходить шлях користувача **через nginx**.

Ідея smoke-тесту дуже проста: це той самий [`ci_by_hand.py`](triggers.md#plain-python), тільки замість команд pytest — запити `curl` до живого стеку, а замість «код 0» — «відповідь така, як очікували». Уся логіка — функція `check` на п'ять рядків:

```bash title="scripts/smoke.sh (скорочено)"
set -euo pipefail
cleanup() { …; docker compose down -v --remove-orphans; }   # завжди: і при успіху, і при помилці
trap cleanup EXIT                  # при помилці спершу ps -a і журнали — їх видно в CI

check() {                          # check "назва" очікуване фактичне
    if [[ "$2" != "$3" ]]; then
        echo "✗ $1: очікували $2, отримали $3" >&2
        exit 1
    fi
    echo "✓ $1"
}

docker compose up -d --build --wait --wait-timeout 180

check "готовність через nginx" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/health/ready")"
check "nginx відповідає" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/nginx-health")"
token="$(curl -sf -X POST "$base/api/admin/token" … | python3 -c '…["access_token"]')"
check "вхід адміна" true "…"
check "запис без токена" 401 "…"
check "збір зі знімка" 168 "$saved"
check "новини в PostgreSQL" '{"count":168}' "$(curl -sf "$base/api/news/count")"

check "/docs на сервері закрито (DOCS_ENABLED=false)" 404 "$(curl -s -o /dev/null -w '%{http_code}' "$base/docs")"
check "заголовки безпеки через nginx" nosniff \
    "$(curl -s -D - -o /dev/null "$base/api/news/count" | tr -d '\r' | awk -F': ' 'tolower($1)=="x-content-type-options" {print $2}')"
check "nginx без версії" "nginx" \
    "$(curl -sI "$base/nginx-health" | tr -d '\r' | awk -F': ' 'tolower($1)=="server" {print $2}')"

# Крок 9: WebSocket живої стрічки через nginx — рукостискання 101 (без Upgrade у nginx було б 400)
check "WebSocket /ws/news через nginx" 101 "$(curl -s -o /dev/null -w '%{http_code}' --http1.1 --max-time 3 \
    -H 'Connection: Upgrade' -H 'Upgrade: websocket' -H 'Sec-WebSocket-Version: 13' \
    -H 'Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==' "$base/ws/news" || true)"
check "Mini App /app" 200 "$(curl -s -o /dev/null -w '%{http_code}' "$base/app")"

check "база й Redis без портів назовні" "" "$(docker compose ps postgres redis --format '{{.Ports}}' | grep -- '->' || true)"
echo "smoke: усе гаразд"
```

| Перевірка | Що доводить |
|---|---|
| `/health/ready` через nginx → 200 | nginx проксює до api, api бачить базу й Redis (крок 10) |
| `/nginx-health` → 200 | сам nginx живий |
| вхід адміна | хеш із `.env` дійшов до api цілим — `$` у лапках не зіпсувався (крок 11) |
| запис без токена → 401 | захист запису працює за nginx так само, як у тестах (крок 8) |
| збір зі знімка → 168, `count` → 168 | шлях запит → api → PostgreSQL, схема з міграцій сервісу `migrate` |
| `/docs` → 404 | Compose справді передав `DOCS_ENABLED=false` (крок 11): карти API на сервері немає. Тест `test_docs_enabled` перевіряє лише функцію, а не `docker-compose.yml` |
| `X-Content-Type-Options: nosniff` через nginx | заголовки безпеки застосунку ([крок 8](../08_security/admin_jwt.md#security-headers)) доходять до клієнта: nginx їх не губить і не перезаписує |
| `Server: nginx` без версії | `server_tokens off` у `nginx.conf` діє (крок 11) |
| WebSocket `/ws/news` → 101 | nginx передає `Upgrade` і `Connection` (окремий `location /ws/`): жива стрічка кроку 9 працює й за проксі |
| `/app` → 200 | Mini App Telegram (крок 9) віддається через nginx |
| база й Redis без портів | `docker-compose.yml` не відкрив їх назовні (крок 11) |

??? question "Подумай: `Sec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==` записано прямо у скрипті. Це секрет?"
    Ні. Це приклад ключа з самого стандарту WebSocket (RFC 6455): клієнт надсилає будь-які 16 випадкових байтів у base64, а сервер у відповідь доводить, що зрозумів протокол. Захисту цей рядок не дає. Але сканер секретів бачить «довгий base64 у заголовку» і має право запідозрити ключ API — тому рядок записано в allowlist `.gitleaks.toml` ([нижче](#supply-chain-result)).

Локальний запуск (Linux-копія кроку, `COMPOSE_PROJECT_NAME=nh12book`, `HTTP_PORT=18082`, `EDGE_SUBNET=10.231.9.0/24 NGINX_IP=10.231.9.10` — щоб не зачепити інші стеки й мережі машини; у CI проєкт зветься `news_hub`, з `name:` у `docker-compose.yml`):

```text
$ time ADMIN_PASSWORD=… ./scripts/smoke.sh
 ...                                          ← docker compose up: postgres, redis — Healthy; migrate — Exited; api, nginx — Healthy
✓ готовність через nginx
✓ nginx відповідає
✓ вхід адміна
✓ запис без токена
✓ збір зі знімка
✓ новини в PostgreSQL
✓ /docs на сервері закрито (DOCS_ENABLED=false)
✓ заголовки безпеки через nginx
✓ nginx без версії
✓ WebSocket /ws/news через nginx
✓ Mini App /app
✓ база й Redis без портів назовні
smoke: усе гаразд

real	0m42.969s
```

Заголовки безпеки перевіряються на звичайному `GET`: `curl -s -D - -o /dev/null` друкує заголовки й викидає тіло. Перша версія перевірки брала `curl -sI`, тобто `HEAD`, а `/api/news/count` на `HEAD` відповідає `405 Method Not Allowed`. Перевірка проходила, бо заголовки є й на помилці, але дивилась не на ту відповідь, яку отримує клієнт. Для `/nginx-health` лишився `curl -sI`: там відповідає сам nginx, і `HEAD` він приймає.

Після нього `docker ps -a` не показує жодного контейнера `nh12book-*`, томів теж немає: `trap cleanup EXIT` прибрав `down -v`.

### Результат: smoke ловить те, чого не бачать тести { #smoke-catches }

У копії кроку «для зручності налагодження» відкриваємо порт бази:

```yaml title="docker-compose.yml (зміна в копії)"
  postgres:
    ...
    ports: ["127.0.0.1:55452:5432"]
    networks: [backend]
```

??? question "Подумай: порт відкрито лише на `127.0.0.1`, не на весь світ. Чи має smoke через це падати?"
    Має — і це свідоме рішення. Для робочої машини `127.0.0.1` — нормально (так і зроблено в `docker-compose.dev.yml`). Але `docker-compose.yml` — файл для сервера, і правило кроку 11 для нього просте: у бази й Redis `ports` немає зовсім. Перевірка не розбирає, «наскільки небезпечно», — вона ловить будь-яке відхилення від правила, поки воно не стало звичкою.

```text
✓ готовність через nginx
✓ nginx відповідає
✓ вхід адміна
✓ запис без токена
✓ збір зі знімка
✓ новини в PostgreSQL
✓ /docs на сервері закрито (DOCS_ENABLED=false)
✓ заголовки безпеки через nginx
✓ nginx без версії
✓ WebSocket /ws/news через nginx
✓ Mini App /app
✗ база й Redis без портів назовні: очікували , отримали 127.0.0.1:55452->5432/tcp
--- smoke впав (код 1): стан і журнали ---
NAME                  IMAGE                COMMAND                  SERVICE    CREATED          STATUS                      PORTS
nh12book-api-1        news_hub:12          "uvicorn news_hub.ap…"   api        30 seconds ago   Up 21 seconds (healthy)     8000/tcp
nh12book-migrate-1    news_hub:12          "alembic upgrade head"   migrate    31 seconds ago   Exited (0) 22 seconds ago
nh12book-nginx-1      nginx:1.27-alpine    "/docker-entrypoint.…"   nginx      30 seconds ago   Up 16 seconds (healthy)     0.0.0.0:18082->80/tcp, [::]:18082->80/tcp
nh12book-postgres-1   postgres:16-alpine   "docker-entrypoint.s…"   postgres   31 seconds ago   Up 30 seconds (healthy)     127.0.0.1:55452->5432/tcp
nh12book-redis-1      redis:7-alpine       "docker-entrypoint.s…"   redis      31 seconds ago   Up 30 seconds (healthy)     6379/tcp
```

Код виходу — 1. Жоден з 609 тестів цього не бачить: вони не читають `docker-compose.yml`. А `cleanup` при помилці спершу друкує `docker compose ps -a` і журнали — у CI це перше, що прочитаєш у червоному job.

## Залежності й секрети: job `supply-chain` { #supply-chain }

**Задача.** Усі jobs вище перевіряють **наш** код. Але в образі — ще 68 чужих пакетів, і `requirements.txt` з `>=` не каже, які саме версії туди потрапили: сьогодні одні, після нового релізу на PyPI — інші, і образ, зібраний у `publish`, може відрізнятися від перевіреного в `docker`. Про вразливість у пакеті, який стоїть в образі, ми дізнаємось лише випадково. А секрет, який колись закомітили й наступним комітом «видалили», лишається в історії git — і в кожному клоні.

**Ідея.** У рецепті написано «борошно вищого ґатунку» — це `requirements.txt`. На складі лежить конкретний мішок з номером партії — це lock. Перевіряють саме мішок: чи це та партія, що в накладній (хеш), чи її не відкликали (база вразливостей). А журнал складу перевіряють від першої сторінки, бо вирвана сторінка в копіях журналу лишається (історія git).

### Lock: точні версії й хеші { #lock }

**Зміна.** Поруч з `requirements.txt` — `requirements.lock`, згенерований `uv`:

```bash
uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
```

```text title="requirements.lock (фрагмент)"
# This file was autogenerated by uv via the following command:
#    uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
aiofiles==25.1.0 \
    --hash=sha256:… \
    --hash=sha256:…
    # via aiogram
…
soupsieve==2.10 ; python_full_version < '3.11.5' \
…
soupsieve==4.1.4 ; python_full_version >= '3.11.5' \
…
```

У ньому 69 записів для 68 пакетів: прямі залежності **і** залежності залежностей, кожна — точна версія і sha256 кожного дозволеного файлу (wheel під кожну платформу, sdist). Маркери бувають і інші: `async-timeout==5.0.1 ; python_full_version < '3.11.3'` (на новіших 3.11 він уже вбудований), пакет лише для `emscripten` (Python у браузері). І образ ставить уже lock:

```dockerfile title="Dockerfile (фрагмент)"
#    Крок 12: не requirements.txt (діапазони «>=»: сьогодні одна версія, завтра інша), а requirements.lock —
#    точні версії всіх пакетів разом із залежностями залежностей і sha256 кожного файлу. --require-hashes:
#    підмінений на PyPI чи по дорозі пакет не встановиться. Оновити: uv pip compile (команда — у файлі).
COPY requirements.lock .
RUN pip install --no-cache-dir --require-hashes -r requirements.lock
```

- **`--require-hashes`** — pip ставить файл, лише якщо його sha256 є в lock. Підмінений на дзеркалі, на PyPI (перезалити ту саму версію не можна, але новий файл до неї додати — так) чи по дорозі пакет не встановиться: хеш не збіжеться.
- **`--universal --python-version 3.11`** — lock для **всіх** платформ і версій Python, які обіцяє проєкт, починаючи з 3.11, а не лише для машини, де його згенерували. Де версії мусять різнитися, `uv` пише обидві з маркером: `soupsieve` вище має два записи (4.x вимагає Python ≥ 3.11.5, для ранніх 3.11 лишається 2.10) — та сама причина, з якої колись розходилися SQLAlchemy 2.0 / 2.1 у [matrix](#matrix). Образ на `python:3.12-slim` бере рядок з `>= '3.11.5'`. Lock, згенерований на Python 3.13 без `--universal`, на Python 3.11.0–3.11.4 просто не встановився б.
- **`requirements.txt` лишається з `>=`.** Це різні обіцянки: `requirements.txt` — «з якими версіями `news_hub` працює» (діапазон; нижні межі перевіряє `min-versions`, верхні — `tests` з найновішими), `requirements.lock` — «що саме стоїть в образі» (одна точка в цьому діапазоні). Якби `requirements.txt` закріпив точні версії, `min-versions` і `tests` перевіряли б одне й те саме, а про несумісність з новим релізом залежності ми дізнались би лише тоді, коли оновили б lock.
- **Lock оновлюють свідомо.** `uv pip compile` бере версії з наявного lock і змінює його, лише коли цього вимагає `requirements.txt`. Оновити все до найновішого — `--upgrade`; один пакет — `--upgrade-package <назва>`. Тести в CI ставлять `requirements-dev.txt` (діапазони) — тобто перевіряють і найновіші версії, і найменші; lock — те, що з цього діапазону їде в образ.

??? question "Подумай: lock фіксує версії, а `tests` ставить найновіші з діапазону. Чи не виходить, що тести перевіряють не те, що в образі?"
    Частково так — тому образ окремо перевіряє job `docker`: `pytest -m docker` і smoke працюють саме з образом, зібраним з lock. А `tests` і `min-versions` перевіряють межі діапазону. Разом вони дають три точки: найменші версії, найновіші й ті, що в образі.

### Результат { #supply-chain-result }

Job складається з трьох перевірок:

```yaml title="news_hub.yml → job supply-chain"
  supply-chain:
    name: залежності й секрети
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v5
        with:
          fetch-depth: 0             # уся історія: секрет, видалений наступним комітом, у git лишається
      - uses: astral-sh/setup-uv@v6
      - name: requirements.lock відповідає requirements.txt
        # uv бере версії з наявного lock: файл змінюється, лише коли змінився requirements.txt
        run: |
          uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock
          git diff --exit-code -- requirements.lock
      - name: відомі вразливості в залежностях образу (pip-audit, база PyPA)
        run: uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
      - name: секрети в історії git (gitleaks; навчальні значення — .gitleaks.toml)
        working-directory: .
        run: >-
          docker run --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo:ro"
          ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner
          --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
```

**1. Lock відповідає `requirements.txt`.** Хтось додав залежність у `requirements.txt`, а lock не перегенерував — образ зібрався б без неї. CI генерує lock заново і порівнює з закоміченим. Локально (2026-12-16) згенерований lock збігся з закоміченим байт у байт. У копії кроку, в чистому git: без змін — `git diff --exit-code` мовчить і повертає 0; додамо `orjson>=3.10` у `requirements.txt` і згенеруємо:

```text
$ uv pip compile requirements.txt --universal --python-version 3.11 --generate-hashes -o requirements.lock -q
$ git diff --exit-code --stat -- requirements.lock
 requirements.lock | 61 +++++++++++++++++++++++++++++++++++++++++++++++++++++++
 1 file changed, 61 insertions(+)
$ echo $?
1
```

Підняти межу, яку lock уже задовольняє (`PyJWT>=2.10`, коли в lock і так новіша), — lock не змінюється, і job зелений: обидва файли досі кажуть правду.

**2. `pip-audit`** звіряє кожну версію з lock з базою вразливостей PyPA (Python Packaging Advisory Database). Перевіряється саме lock — те, що стоїть в образі, а не те, що випадково стоїть на машині CI. `--disable-pip` і `--require-hashes`: pip-audit не ставить пакети, щоб дізнатися залежності, — у lock вони вже всі. Версія pip-audit — точна (`==2.10.1`), як і все в CI: новий реліз інструмента не має змінювати результат без нашого коміту.

```text
$ uvx pip-audit==2.10.1 -r requirements.lock --require-hashes --disable-pip --progress-spinner off
No known vulnerabilities found
```

Коли базу поповнять і вразливість знайдеться в нашій версії, job почервоніє **без жодної зміни коду** — на наступному PR. Так і має бути: виправлення — `uv pip compile --upgrade-package <пакет>` і новий lock.

??? question "Подумай: job став червоним, хоча ніхто нічого не змінював. Це баг CI?"
    Ні — це CI робить свою роботу. Код той самий, але змінився світ: про версію, яка вчора вважалась безпечною, сьогодні відомо, що вона вразлива. Зелений CI і далі означав би «образ безпечний», а це вже неправда.

**3. gitleaks** шукає секрети (ключі API, токени, приватні ключі) за понад сотнею стандартних правил. `fetch-depth: 0` — уся історія, а не лише останній коміт: секрет, «видалений» наступним комітом, у git лишається, і його бачить кожен, хто склонує репозиторій. Образ gitleaks — з точною версією; репозиторій змонтовано лише для читання (`:ro`), `--redact` ховає знайдене значення з журналу, бо журнали Actions публічного репозиторію бачать усі. З кореня репозиторію: `--log-opts` бере всі гілки, крім `gh-pages`: там лише зібрана книга, яку щоразу генерують з `main`, а історія цієї гілки — сотні мегабайтів повних копій сайту, і сканування з нею не вкладається в `timeout-minutes`.

```text
$ docker run --rm -v "$PWD:/repo:ro" ghcr.io/gitleaks/gitleaks:v8.30.1 git /repo --config /repo/.gitleaks.toml --redact --no-banner \
    --log-opts="--exclude=refs/remotes/origin/gh-pages --all"
INF 93 commits scanned.                       ← час на початку рядків прибрано
INF scanned ~20743357 bytes (20.74 MB) in 3.3s
INF no leaks found
```

Без allowlist, лише стандартні правила — `WRN leaks found: 15` (число росте з кожним новим прикладом у книзі). Усі — навчальні значення, які книга показує навмисно: підроблений токен `alg: none` у `test_admin_api.py` кожного з п'яти кроків 8–12, приклади JWT і секретів на сторінках про безпеку й секрети та в прикладі налаштувань (`settings_demo.py`), зразковий ключ WebSocket з RFC 6455 у `smoke.sh` — і ті самі рядки ще раз у зібраному сайті книги в гілці `gh-pages` (`index.html`, `search_index.json`). У `.gitleaks.toml` для них 8 точних рядків. Вони — у `.gitleaks.toml` у корені репозиторію:

```toml title=".gitleaks.toml (фрагмент)"
[extend]
useDefault = true

[[allowlists]]
description = "навчальні значення книги, не секрети"
regexes = [
  # JWT з alg: none — тести перевіряють, що такий токен відхиляється (test_admin_api.py, кроки 8–12)
  '''eyJhbGciOiJub25lIn0\.eyJzdWIiOiJhZG1pbiIsInJvbGUiOiJhZG1pbiJ9\.''',
  …
]
```

Кожне значення — **точним рядком**, а не винятком на цілу папку `tests/` чи `docs/`: справжній секрет, покладений туди, сканер усе одно знайде. Тому й `.gitleaks.toml` — у `paths` тригерів workflow: зміна allowlist — теж привід перевірити все.

!!! warning "Нове навчальне значення — новий рядок allowlist або червоний CI"
    Сторінка книги, яка покаже повний `JWT_SECRET` перевірочного стеку чи інший «схожий на ключ» рядок, зробить job
    `supply-chain` червоним на наступному PR. Тому сторінки кроку 11 показують такі значення скорочено (`'…'`).

**`publish` чекає й на `supply-chain`.** `needs: [tests, min-versions, postgres, types, supply-chain, docker]` — образ з пакетом з відомою вразливістю чи з комітом із секретом у реєстр не потрапить ([розділ 3](order_and_parallel.md#needs)).

## Зелений CI, що нічого не перевіряє { #or-true }

Найнебезпечніша помилка в workflow — крок, який не може впасти:

```yaml
      - run: pytest || true
```

```text
$ bash -c 'set -e; false || true; echo "після || true код: $?"'
після || true код: 0
```

`|| true` робить код виходу нульовим за будь-якого результату. Тести можуть падати скільки завгодно — CI зелений. Зелений CI, що нічого не перевіряє, гірший за відсутній: йому вірять. Так само небезпечні `continue-on-error: true` на кроці з тестами і `pytest -x … ; echo done` в одному `run:` без `set -e`.

??? question "Подумай: у `smoke.sh` теж є `|| true` — у перевірці WebSocket і портів. Чому там можна?"
    Бо там `|| true` стоїть **усередині** `$(…)`, яка лише **збирає значення** для порівняння, а рішення «зелено чи червоно» приймає `check`. `curl` на WebSocket може завершитися з кодом ≠ 0 (з'єднання після `101` відкрите, і його обриває `--max-time 3`), а `grep` без збігів завершується з кодом 1; без `|| true` `set -e` зупинив би скрипт раніше, ніж `check` порівняв би значення. Правило: `|| true` можна там, де далі є явна перевірка результату, і не можна на кроці, який сам є перевіркою.

## Правило { #rule }

!!! tip "Правило"
    Кожна обіцянка проєкту — свій job: версії Python — matrix, нижні межі — `uv --resolution lowest-direct`, продакшн-база — `services` з healthcheck і `alembic check`, типи — `mypy --strict`, зібрана система — тести образу й smoke через nginx; те, що їде в образ, — lock з хешами, `pip-audit` і gitleaks по всій історії. Тести без списку руками, один прогін, без `|| true`. Кожну перевірку хоч раз бачили червоною. Усе, що робить job, запускається локально тими самими командами.

## Підсумок { #summary }

- Тести знаходить pytest; швидкі `-m unit` — першими, повний прогін — другим.
- Matrix 3.11 / 3.13 перевіряє «старий Python + нові пакети»; саме вона показала зависання одного тесту на 3.11.
- `min-versions` (`lowest-direct`) ловить неправдиві нижні межі: `PyJWT>=2.4` → `1 failed`.
- `postgres`: справжні PostgreSQL і Redis; `alembic check` ловить модель без міграції, якої не бачить жоден з 609 тестів.
- `docker`: 6 тестів образу і 12 перевірок smoke через nginx; smoke ловить відкритий порт бази.
- `supply-chain`: lock з хешами, `pip-audit`, gitleaks по всій історії з точковим allowlist.
- `|| true` на кроці-перевірці робить CI зеленим назавжди.

## Перевір себе { #self-check }

1. Чому список тестових модулів у workflow — погана ідея?
2. Що перевіряє `min-versions` і чому звичайні jobs цього не бачать?
3. Чому `alembic check` знаходить «забуту міграцію», а 609 тестів — ні?
4. Чим `requirements.lock` відрізняється від `requirements.txt` і що з них ставить образ?
5. Де `|| true` допустимий, а де небезпечний?

??? success "Відповіді"
    1. Новий файл тестів не потрапляє в CI, поки його не допишуть руками, — а зелена галочка цього не показує.
    2. Що нижні межі в `requirements.txt` правдиві: ставить найменші дозволені версії. Звичайні jobs ставлять найновіші, і стара версія в них ніколи не з'являється.
    3. Тестові бази створюються з моделей (`create_all`), тож колонка в них є. `alembic check` порівнює моделі зі схемою, яку дають **міграції** — як у продакшні.
    4. `requirements.txt` — діапазони (з чим проєкт працює), lock — точні версії й хеші всіх 68 пакетів (що саме в образі). Образ ставить lock з `--require-hashes`.
    5. Допустимий усередині збору значення, яке далі явно перевіряють (`check` у `smoke.sh`). Небезпечний на кроці, що сам є перевіркою (`pytest || true`).

**Далі:** [GitHub Actions needs: порядок і паралельні jobs](order_and_parallel.md).

**Офіційна документація:** [GitHub Actions: Service containers](https://docs.github.com/en/actions/tutorials/use-containerized-services/use-docker-service-containers) — PostgreSQL і Redis у CI; [mypy](https://mypy.readthedocs.io/en/stable/) — перевірка типів.
