---
title: ".env файл у Python: pydantic-settings і BaseSettings"
description: "Як читати .env файл у Python через pydantic-settings: BaseSettings, типи й обмеження, пріоритет змінних середовища, SecretStr для паролів і типові пастки."
---

# .env файл у Python: pydantic-settings і BaseSettings

**Коротко.** Опиши налаштування класом від `BaseSettings` і вкажи `env_file=".env"`: бібліотека pydantic-settings прочитає змінні, перевірить типи й зупинить запуск, якщо чогось бракує. Змінна середовища сильніша за рядок у `.env`. Паролі тримай у `SecretStr`, а сам `.env` не додавай у git.

> **Що ти винесеш з цього розділу.** Ти знатимеш, звідки застосунок бере налаштування і яке джерело перемагає, коли значення є в кількох місцях. Ти опишеш налаштування моделлю `pydantic-settings`: з типами, обмеженнями й прихованими секретами, і з падінням одразу при старті, якщо щось не так. І ти побачиш на запуску чотири пастки: чужий ключ у `.env`, секрет у тексті помилки, `.env`, який «не знаходиться», і `$`, який з'їдає частину пароля.

## Історія: застосунок, який «запустився» { #problem }

Дмитро розгортає API нотаток на сервер. Налаштування в коді читаються так: `int(os.getenv("APP_WORKERS", "1"))`. Він задає змінну `APP_WROKERS=4` — з одруківкою. Застосунок стартує без жодної помилки. Тиждень він працює з одним обробником замість чотирьох, і Дмитро не розуміє, чому сервер такий повільний.

Потім він помічає в журналі рядок налагодження: `config = {...}`. У ньому адреса бази разом з паролем, відкритим текстом. Дмитро сам колись написав `print(config)` і забув.

Дмитро переходить на `pydantic-settings`, щоб помилки ловились при старті. І тут нова біда: застосунок не стартує взагалі. Причина — рядок `DOCKER_PORT=8080` у файлі `.env`, який потрібен Docker Compose, а не застосунку. А коли Дмитро виправляє й це, у журналі CI з'являється значення `JWT_SECRET` — у тексті помилки перевірки.

Адреса бази, ключ JWT, токен бота різні на ноутбуці, в тестах і на сервері, і в коді їх бути не повинно. Зазвичай їх беруть зі змінних середовища. `os.getenv("APP_WORKERS", "1")` повертає рядок, мовчки підставляє значення за замовчуванням, коли змінну забули, а пароль друкується в журнал разом з усім іншим. `pydantic-settings` описує налаштування моделлю: типи, обмеження, джерела з чітким пріоритетом, приховані секрети й помилка одразу при старті. Але в нього є свої пастки: `.env` з чужим ключем валить старт, а секрет може потрапити в журнал через текст помилки. Розгадку історії Дмитра отримаєш [наприкінці](#solution).

Спершу подивимось на першу проблему на ділі. Змінна задана з одруківкою, а код читає правильну назву:

```text
$ APP_WROKERS=4 python -c 'import os; workers = os.getenv("APP_WORKERS", "1"); print(repr(workers), type(workers).__name__)'
'1' str
```

??? question "Подумай: що з цього виводу мало б насторожити Дмитра? І чому `os.getenv` нічого не сказав?"
    Дві речі. Значення — `'1'`, тобто стандартне, а не задане. І тип — `str`, рядок, а не число: перетворювати його доведеться вручну.

    `os.getenv` нічого не сказав, бо для нього немає різниці між «змінну не задали» і «змінну задали з одруківкою». Він бачить лише: змінної `APP_WORKERS` немає — отже, повертаю запасне значення. Тиха поломка.

## Ідея: записка для няні { #idea }

Ти залишаєш дитину з нянею. Як вона дізнається, о котрій вкладати дитину спати? Відповідь може бути в кількох місцях:

1. **Ти сказав особисто**, на порозі: «Сьогодні о дев'ятій».
2. **Записка на холодильнику**, яку ти написав сьогодні.
3. **Зошит у шухляді** з постійними правилами дому.
4. **Запечатаний конверт** з кодом від сейфа. Няня може ним скористатися, але не читає вголос і не переписує.
5. **«Як завжди»** — звичка, якщо ніде нічого не написано.

Розумна няня бере відповідь з **першого** місця, де вона є. Сказане особисто сильніше за записку, записка — за зошит, зошит — за звичку.

??? question "Подумай: у зошиті написано «о восьмій», а на холодильнику — «о дев'ятій». Що вибере няня? А якщо в записці написано «о дев'ятій вечора» з помилкою: «о дев'яцій»?"
    - Записку на холодильнику: вона вище за зошит.
    - А з помилкою — краще, щоб няня **одразу подзвонила** й перепитала, а не тихо вклала дитину «як завжди». Помилка в правилі має бути помічена до того, як щось піде не так.

    Це дві головні ідеї `pydantic-settings`: **чіткий порядок джерел** і **падіння при старті**, якщо значення погане. А запечатаний конверт — це `SecretStr`.

## Ментальна модель { #mental-model }

Ось ті самі джерела, але в `pydantic-settings`. Значення шукається зліва направо:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;

    I["1. Settings(x=...)<br>аргументи"] --> E["2. змінні середовища"] --> D["3. файл .env"] --> S["4. secrets_dir<br>(Docker secrets)"] --> F["5. значення<br>за замовчуванням"]
    I -.->|"перемагає перше знайдене"| R["модель Settings:<br>типи, Field, SecretStr"]

    class I,E,D,S,F step
    class R success
```

Значення береться з першого джерела, де воно є. Якщо ввімкнено `cli_parse_args=True`, аргументи командного рядка стоять ще вище за аргументи `Settings(...)`.

Що означає кожне джерело:

1. **Аргументи `Settings(...)`** — значення, передані прямо в коді. Найчастіше — у тестах. Це «сказав особисто».
2. **Змінні середовища** — пари «назва = значення», які операційна система передає процесу при запуску. Їх задає Docker Compose (`environment:`), CI чи команда `export`. Це «записка на холодильнику».
3. **Файл `.env`** — текстовий файл з рядками `НАЗВА=значення`. Його ще називають **dotenv**. Зручний для розробки на ноутбуці. Це «зошит у шухляді».
4. **`secrets_dir`** — папка, де кожен файл містить одне значення, а назва файлу — назва поля. Так передають секрети Docker і Kubernetes (`/run/secrets`). Це «запечатаний конверт».
5. **Значення за замовчуванням** — те, що написано в моделі після `=`. Це «як завжди».

`BaseSettings` — це базовий клас, як `BaseModel`, але поля він заповнює сам з цих джерел. Налаштовують його через `SettingsConfigDict`:

| Параметр `SettingsConfigDict` | Що робить |
|---|---|
| `env_prefix="APP_"` | поле `database_url` читається зі змінної `APP_DATABASE_URL` |
| `env_file=".env"` | файл dotenv; шлях — **відносно поточної папки**, а не модуля |
| `secrets_dir="/run/secrets"` | кожен файл — одне значення (Docker/Kubernetes secrets) |
| `env_nested_delimiter="__"` | `APP_DB__HOST` → `settings.db.host` |
| `case_sensitive` | за замовчуванням `False`: `app_database_url` теж підходить |
| `extra` | за замовчуванням **`"forbid"`** — на відміну від `BaseModel`, де `"ignore"` |
| `dotenv_filtering="match_prefix"` | з `.env` брати лише ключі з префіксом (pydantic-settings ≥ 2.14) |

Прочитаймо таблицю:

- **`env_prefix`** — спільний початок назв змінних. Він відділяє твої змінні від чужих (`PATH`, `HOME`…).
- **`env_file`** — де шукати `.env`. Увага: шлях рахується від папки, **з якої запустили** процес.
- **`secrets_dir`** — папка з файлами-секретами.
- **`env_nested_delimiter`** — роздільник для вкладених налаштувань: `APP_DB__HOST` стане `settings.db.host`.
- **`case_sensitive`** — чи враховувати регістр літер у назвах. За замовчуванням ні.
- **`extra`** — що робити з невідомими ключами. Тут пастка: у `BaseSettings` за замовчуванням вони **заборонені**.
- **`dotenv_filtering`** — з'явився в pydantic-settings 2.14: брати з `.env` лише ключі з префіксом.

## Пріоритет джерел { #priority }

Перевіримо порядок на запуску. Скрипт [`examples/settings/settings_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/settings/settings_demo.py) створює тимчасову папку з `.env` і `secrets_dir`. Поле `environment` є в кількох джерелах одночасно:

```python title="settings_demo.py (фрагмент)"
class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="APP_", env_file=work / ".env", secrets_dir=secrets,
                                      extra="ignore")

    environment: str = "from-default"
    database_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    workers: int = 1
```

Рядок за рядком:

- **`env_prefix="APP_"`** — поле `environment` читається зі змінної `APP_ENVIRONMENT`.
- **`env_file=work / ".env"`** — шлях до `.env` у тимчасовій папці.
- **`secrets_dir=secrets`** — у цій папці лежить файл `app_environment` з текстом `from-secrets-dir`.
- **`extra="ignore"`** — невідомі ключі ігнорувати (чому це важливо — у [наступному розділі](#extra)).
- **`database_url: str`** — без значення за замовчуванням, отже обов'язкове.
- **`jwt_secret: SecretStr = Field(min_length=32)`** — секрет, щонайменше 32 символи.
- **`workers: int = 1`** — число, за замовчуванням 1.

Скрипт по черзі додає джерела: спершу є значення за замовчуванням, `secrets_dir` і `.env`; потім додається змінна середовища; потім — аргумент. Наприкінці рядок прибирають з `.env`.

??? question "Подумай: яке значення `environment` буде на кожному з чотирьох кроків?"
    ```text
    --- 1. пріоритет джерел для environment
       default ← secrets_dir ← .env                 from-dotenv
       + змінна середовища                          from-os-environ
       + аргумент Settings(environment=...)         from-init
       без .env-рядка: secrets_dir                  from-secrets-dir
    ```

    Щоразу перемагає найвище джерело з тих, що є. Коли рядок з `.env` прибрали, наступним за силою виявився `secrets_dir`, а не значення за замовчуванням.

Практичний наслідок: `.env` — для розробки, а на сервері значення приходять змінними середовища (`environment:` у Compose, секрети CI) і перекривають `.env`, якщо він випадково опинився в образі.

## Чужий ключ у `.env` { #extra }

Тепер друга проблема Дмитра. У `.env` скрипта, крім змінних з префіксом `APP_`, є рядок `DOCKER_PORT=8080`. Скрипт пробує завантажити налаштування з `extra` за замовчуванням, а потім — з `dotenv_filtering="match_prefix"`.

??? question "Подумай: `DOCKER_PORT` не має префікса `APP_`. Чи помітить його `BaseSettings`?"
    Помітить і відмовиться стартувати:

    ```text
    --- 0. чужий ключ у .env (DOCKER_PORT)
       extra за замовчуванням                       ValidationError: extra_forbidden ('docker_port',)
                                                    str(exc) містить: Extra inputs are not permitted [type=extra_forbidden, input_value='8080', input_type=str]
       dotenv_filtering="match_prefix" (≥ 2.14)     postgresql://notes:dotenv-pass@db/notes
    ```

    З `.env` `BaseSettings` читає **всі** ключі, а не лише ті, що з префіксом. І зайвий ключ — помилка `extra_forbidden`. З `dotenv_filtering="match_prefix"` чужий ключ пропускається, і налаштування завантажуються.

Один `.env` зазвичай обслуговує і застосунок, і Compose (`POSTGRES_PASSWORD`, `DOCKER_PORT`). `BaseSettings` за замовчуванням забороняє зайві ключі з `.env` — навіть з `env_prefix`, навіть якщо ключ без префікса. Змінні середовища на це не впливають: у них завжди повно чужого. Розв'язки:

- `extra="ignore"` — зайві ключі ігноруються, але одруківку в назві (`APP_DATABSE_URL`) теж ніхто не помітить;
- `dotenv_filtering="match_prefix"` — з `.env` беруться лише ключі з префіксом, а одруківка з префіксом і далі дасть помилку. Потрібна pydantic-settings 2.14+.

??? question "Подумай: чому `dotenv_filtering` кращий за `extra="ignore"`? Згадай одруківку `APP_WROKERS` з історії."
    З `extra="ignore"` рядок `APP_WROKERS=4` у `.env` мовчки ігнорується — та сама тиха поломка, що й з `os.getenv`. А з `dotenv_filtering="match_prefix"` ключ з префіксом `APP_`, якого немає в моделі, і далі дає `extra_forbidden`. Чужі ключі (без префікса) пропускаються, а свої одруківки — ні.

## `SecretStr` { #secret }

`SecretStr` — тип для рядків, які не можна показувати: паролів, токенів, ключів. Це «запечатаний конверт» з нашої аналогії. Скрипт перевіряє, як секрет виглядає в усіх звичних способах вивести значення.

??? question "Подумай: `print(settings)` друкує всі налаштування. Що буде на місці `jwt_secret`? А на місці пароля всередині `database_url: str`?"
    ```text
    --- 2. SecretStr
       repr: SecretStr('**********') | str: ********** | f-рядок: **********
       get_secret_value(): dotenv-secre…
       print(settings): environment='from-secrets-dir' database_url='postgresql://notes:dotenv-pass@db/notes' jwt_secret=SecretStr('**********') admin_hash= …
       model_dump(): SecretStr | model_dump(mode='json'): **********
       database_url (str) у print(settings): True
       JSON Schema: {"format": "password", "minLength": 32, "title": "Jwt Secret", "type": "string", "writeOnly": true}
    ```

    `jwt_secret` — зірочки. А пароль `dotenv-pass` у `database_url` надрукувався повністю: для Pydantic це звичайний рядок, і він не знає, що всередині пароль.

Розберемо кожен рядок виводу:

1. **`repr`, `str`, f-рядок** — усі три дають зірочки.
2. **`get_secret_value()`** — єдиний спосіб отримати справжнє значення. (Скрипт друкує лише перші 12 символів.)
3. **`print(settings)`** — секрет схований, але `database_url` з паролем видно.
4. **`model_dump()`** — у словнику Python поле лишається об'єктом `SecretStr`. А в `mode='json'` — зірочки.
5. **Перевірка `"dotenv-pass" in str(settings)`** — `True`: пароль справді є в тексті.
6. **JSON Schema** — опис поля для документації: `"format": "password"` і `"writeOnly": true` («лише для запису, не віддається»).

- **`repr`, `str`, f-рядок — зірочки.** Значення видає лише `get_secret_value()`. Його викликають у місці використання: `jwt.encode(..., key=settings.jwt_secret.get_secret_value())`.
- **`model_dump(mode="json")` теж дає зірочки.** Записати налаштування в JSON і прочитати назад не вийде: секрет стане `**********`.
- **Пароль усередині звичайного рядка не захищений.** `database_url: str` з паролем у середині адреси надрукувався повністю. Або `SecretStr` для всієї адреси, або пароль окремим полем `SecretStr`, а адреса збирається в коді.
- `str(settings.jwt_secret)` там, де потрібне значення, дає `"**********"` — і помилку автентифікації, а не витік. Так помилка з `SecretStr` безпечніша.

## Помилки при старті { #startup }

Головна обіцянка `pydantic-settings` — **fail fast**, «падай швидко»: погане значення зупиняє застосунок одразу при старті, а не через тиждень роботи. Скрипт перевіряє чотири ситуації: закороткий секрет, слово замість числа, `.env` при запуску з іншої папки і назву змінної в нижньому регістрі.

??? question "Подумай: `APP_JWT_SECRET=short-secret` — закороткий, а поле має тип `SecretStr`. Чи буде значення `short-secret` у тексті помилки?"
    Буде:

    ```text
    --- 4. помилки при старті
       APP_JWT_SECRET закороткий (SecretStr)        ValidationError: too_short ('jwt_secret',)
                                                    str(exc) містить: Value should have at least 32 items after validation, not 12 [type=too_short, input_value='short-secret', inpu
       APP_WORKERS=four                             ValidationError: int_parsing ('workers',)
                                                    str(exc) містить: Input should be a valid integer, unable to parse string as an integer [type=int_parsing, input_value='four', i
       env_file='.env', запуск з іншої папки        default-not-from-env
       змінна в нижньому регістрі                   lowercase-name
    ```

    `input_value='short-secret'`. `SecretStr` ховає значення лише тоді, коли воно вже пройшло перевірку. А тут перевірка не пройшла, і Pydantic показує, що саме прийшло. Це та сама колонка `input`, про яку йшлося в розділі [`ValidationError`](validation_error.md#mental-model).

Розберемо всі чотири рядки:

- **Fail fast — головна перевага.** `WORKERS=four` не стане мовчки `1`: застосунок не запуститься, і в повідомленні буде назва поля.
- **Але текст помилки містить `input_value` — навіть для `SecretStr`.** Секрет, що не пройшов `min_length`, опиниться в трасуванні при старті, а значить, у журналах контейнера й CI. `SecretStr` ховає значення лише після успішної перевірки.
- **`env_file=".env"` шукається від поточної папки.** Запуск `pytest` з кореня репозиторію чи `uvicorn` з іншої папки — і `.env` мовчки не знайдено, підставились значення за замовчуванням. Надійніше — шлях відносно модуля: `Path(__file__).parent.parent / ".env"`. Для налагодження pydantic-settings 2.15+ виводить, звідки взяте кожне значення: `PYDANTIC_SETTINGS_DEBUG=1` разом з рівнем журналу `DEBUG`.
- **Назви змінних нечутливі до регістру** за замовчуванням.

`Path(__file__)` — шлях до файлу з кодом, де написано цей рядок. `.parent` — його папка. Такий шлях не залежить від того, звідки запустили процес.

## Один екземпляр на процес { #cache }

`Settings()` щоразу читає змінні середовища, `.env` і файли секретів. Тому налаштування створюють один раз:

```python
@lru_cache
def get_settings() -> Settings:
    return Settings()

SettingsDep = Annotated[Settings, Depends(get_settings)]
```

`@lru_cache` — декоратор зі стандартної бібліотеки `functools`. Він запам'ятовує результат функції: перший виклик створює `Settings()`, а всі наступні повертають той самий об'єкт. `Depends(get_settings)` дає налаштування маршрутам FastAPI як залежність.

У тестах — `app.dependency_overrides[get_settings] = lambda: Settings(database_url="sqlite://", ...)`, а між тестами — `get_settings.cache_clear()`. У pydantic-settings 2.16+ є вбудовані `Settings.settings_cached()` і `Settings.settings_clear_cache()`, але `lru_cache` працює на будь-якій версії, і саме його показує документація FastAPI.

??? question "Подумай: `settings_cached()` викликали двічі, потім `settings_clear_cache()`, потім знову `settings_cached()`. Той самий об'єкт, що й першого разу?"
    ```text
    --- 5. один екземпляр на процес
       settings_cached() двічі — той самий об'єкт: True
       після settings_clear_cache(): False
       from pydantic import BaseSettings: PydanticImportError `BaseSettings` has been moved to the `pydantic-settings` package. See https://pydantic.dev
    ```

    Ні: після очищення кешу створюється новий об'єкт. Останній рядок — про старий код: у Pydantic 1 `BaseSettings` був у самому `pydantic`, а в Pydantic 2 його винесли в окремий пакет `pydantic-settings`.

## `$` у `.env` { #dollar }

Остання пастка — символ `$`. Він часто трапляється в хешах паролів: хеш bcrypt виглядає як `$2b$12$...`. **Хеш** — це результат односторонньої функції від пароля: за ним можна перевірити пароль, але не можна його відновити. **bcrypt** — поширений алгоритм такого хешування.

У `.env` скрипта той самий хеш записано двічі: в одинарних лапках і без лапок. А ще є рядок `APP_GREETING='hello-${DEMO_NAME}'`, де `DEMO_NAME=olena` — змінна середовища.

??? question "Подумай: чи підставить pydantic-settings значення `${DEMO_NAME}`, якщо воно в одинарних лапках? І чи зіпсує `$2b` без лапок?"
    ```text
    --- 3. $ у .env
       у лапках: $2b$12$abcdefghijklmnopqrstuv | без лапок: $2b$12$abcdefghijklmnopqrstuv
       ${DEMO_NAME} в одинарних лапках: hello-olena
    ```

    `${DEMO_NAME}` підставився навіть в одинарних лапках. А хеш без лапок лишився цілим: `$2b` без фігурних дужок pydantic-settings не чіпає.

pydantic-settings читає `.env` через `python-dotenv`. Той підставляє лише форму з фігурними дужками `${ІМ'Я}` — і **навіть в одинарних лапках**. `$2b` без дужок лишається як є. **Docker Compose** підставляє і `$ІМ'Я`, тож хеш bcrypt `$2b$12$...` без лапок обрізається; одинарні лапки в `.env` для Compose від цього рятують. Саме так обрізався хеш у складнішому проєкті, News Hub ([крок 11](../tutorials/11_compose_deploy/index.md)). Той самий `.env` читають два різні парсери з різними правилами: значення з `$` беруть в одинарні лапки й перевіряють при старті, що прийшло те, що очікували (як `BCRYPT_HASH.fullmatch` у News Hub).

**Парсер** тут — програма, яка читає файл `.env` і розбирає його на пари «назва = значення». Пастка в тому, що парсерів два, і правила в них різні.

## Розгадка історії { #solution }

Повернімось до Дмитра.

??? question "Подумай: що з вивченого закриває кожну з його чотирьох проблем?"
    1. **Одруківка `APP_WROKERS` і рядок замість числа.** Модель `Settings` з `workers: int` і `dotenv_filtering="match_prefix"`: слово замість числа дасть `int_parsing` при старті, а одруківка в `.env` з префіксом — `extra_forbidden`. (Одруківку в змінній *середовища* не зловить ніщо: там завжди повно чужих змінних. Тому важливі значення роблять обов'язковими — без значення за замовчуванням.)
    2. **Пароль у журналі через `print(config)`.** `SecretStr` для секретів, і пароль не всередині звичайного рядка `database_url`.
    3. **`DOCKER_PORT` валить старт.** `dotenv_filtering="match_prefix"` (або `extra="ignore"`, якщо версія старіша за 2.14).
    4. **Секрет у журналі CI.** Текст `ValidationError` містить `input_value`. Для секретів — власна перевірка з повідомленням без значення.

## Далі, у новинах { #news-hub }

Складніший проєкт книги, News Hub, пішов іншою дорогою і не використовує `pydantic-settings`. Налаштування читаються `os.getenv` у модулях, а секрети й пов'язані значення — функціями-завантажувачами, які діють за тим самим принципом fail fast:

```python title="steps/12_ci_cd/news_hub/security.py (фрагмент)"
def load_admin_settings(env: Mapping[str, str] = os.environ) -> AdminSettings | None:
    """None — адмінку не налаштовано (ендпоінти запису → 503). Налаштовано погано — RuntimeError при старті."""
    secret, password_hash = env.get("JWT_SECRET", ""), env.get("ADMIN_PASSWORD_HASH", "")
    if not secret and not password_hash:
        return None
    if len(secret) < MIN_SECRET_LENGTH:
        raise RuntimeError(f"JWT_SECRET має бути не коротшим за {MIN_SECRET_LENGTH} символи; "
                           "згенеруй: python -m news_hub.security")
```

Рядок за рядком:

1. **`env: Mapping[str, str] = os.environ`** — функція читає не глобальний `os.environ` напряму, а те, що їй передали. За замовчуванням — справжнє середовище, у тестах — звичайний словник.
2. **Обидва значення порожні** — адмінку просто не налаштовано: `None`, а ендпоінти запису відповідають `503`.
3. **Секрет закороткий** — `RuntimeError` при старті. Повідомлення каже, що не так і як виправити, але **не містить** самого секрету.

| | News Hub (`os.getenv` + завантажувачі) | `pydantic-settings` |
|---|---|---|
| типи | вручну: `int(os.getenv("RATE_LIMIT_REQUESTS", "5"))` | з анотацій |
| помилка при старті | для секретів і адмінки — `RuntimeError` без значення секрету | для всіх полів — `ValidationError`, **з** `input_value` |
| «не налаштовано» | `None` → ендпоінти відповідають `503` | <code>str &#124; None = None</code> |
| тести | функції приймають `env: Mapping`, тест передає словник | `Settings(...)` або `dependency_overrides` |
| `.env` | читає лише Compose (`env_file: .env`) | читає сам застосунок |

Повідомлення помилки в News Hub свідомо не містить значення секрету — те, чого `pydantic-settings` за замовчуванням не гарантує.

Як ці завантажувачі поводяться на поганих значеннях, видно в розділі [Де перевіряти дані](trust_boundary.md#env).

## Пастки { #traps }

Кожна пастка тут — розбіжність між тим, що ти очікуєш від налаштувань, і тим, що відбувається. Спробуй передбачити наслідок.

### Справа 1: старий імпорт { #trap-import }

Код з давнього прикладу: `from pydantic import BaseSettings`.

??? question "Подумай: що станеться в Pydantic 2?"
    `PydanticImportError`: `BaseSettings` переїхав в окремий пакет.

    **Правило:** `pip install pydantic-settings`; `from pydantic_settings import BaseSettings`.

### Справа 2: спільний `.env` { #trap-shared-env }

Один `.env` для Compose і застосунку. У ньому `POSTGRES_PASSWORD` і `DOCKER_PORT`.

??? question "Подумай: що побачиш при старті з `extra` за замовчуванням?"
    `extra_forbidden`: застосунок не стартує через чужі ключі.

    **Правило:** `dotenv_filtering="match_prefix"` або `extra="ignore"`.

### Справа 3: `.env`, який «не працює» { #trap-env-file }

`env_file=".env"`. Локально все працює, а `pytest` з кореня репозиторію бере значення за замовчуванням.

??? question "Подумай: чому?"
    Шлях `.env` рахується від поточної папки процесу. З іншої папки файл мовчки не знаходиться.

    **Правило:** шлях від `__file__`.

### Справа 4: `Settings()` у кожному запиті { #trap-per-request }

Маршрут створює `Settings()` на кожен запит.

??? question "Подумай: що відбувається щоразу?"
    Читання змінних середовища, файлу `.env` і файлів секретів — на кожен запит.

    **Правило:** `@lru_cache` або `settings_cached()`.

### Справа 5: `str()` замість значення { #trap-str-secret }

Рядок підключення до бази складають так: `f"postgresql://news:{settings.db_password}@db/news"`, де `db_password: SecretStr`.

??? question "Подумай: з яким паролем застосунок спробує підключитися?"
    З `**********`. f-рядок викликає `str()`, а `SecretStr` віддає зірочки. Буде помилка автентифікації — зате не витік.

    **Правило:** `get_secret_value()`.

### Справа 6: пароль у звичайному рядку { #trap-url-password }

`database_url: str = "postgresql://news:secret@db/news"`.

??? question "Подумай: що надрукує `print(settings)`?"
    Усю адресу разом з паролем: для Pydantic це звичайний рядок.

    **Правило:** `SecretStr` для адреси або пароля.

### Справа 7: `min_length` на секреті { #trap-min-length }

`jwt_secret: SecretStr = Field(min_length=32)`. На сервері задали закороткий секрет.

??? question "Подумай: що потрапить у журнал старту контейнера?"
    Сам секрет — у `input_value` тексту помилки.

    **Правило:** перевірка у валідаторі з власним повідомленням без значення.

### Справа 8: `$` без лапок { #trap-dollar }

У `.env` для Compose: `ADMIN_PASSWORD_HASH=$2b$12$...` без лапок.

??? question "Подумай: що отримає застосунок?"
    Обрізаний рядок. Compose сприйняв частину після `$` як назву змінної, такої змінної немає, і на її місце підставився порожній рядок.

    **Правило:** одинарні лапки.

### Справа 9: `.env` у git { #trap-git }

Файл `.env` з робочими паролями випадково закомітили.

??? question "Подумай: чи досить видалити його наступним комітом?"
    Ні. Файл лишається в історії назавжди, і будь-хто з доступом до репозиторію його дістане.

    **Правило:** `.env` у `.gitignore`, у репозиторії — `.env.example`. Секрет, що потрапив у git, змінюють.

### Усі пастки разом { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `from pydantic import BaseSettings` | `PydanticImportError` у Pydantic 2 | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` |
| спільний `.env` для Compose і застосунку з `extra` за замовчуванням | `extra_forbidden` при старті | `dotenv_filtering="match_prefix"` або `extra="ignore"` |
| `env_file=".env"` | залежить від папки запуску; мовчки не знаходиться | шлях від `__file__` |
| `Settings()` у кожному запиті | читання файлів на кожен запит | `@lru_cache` або `settings_cached()` |
| `str(settings.secret)` для підключення | `"**********"` замість пароля | `get_secret_value()` |
| пароль у `database_url: str` | надрукується з `print(settings)` | `SecretStr` для адреси або пароля |
| `min_length` на `SecretStr` і журнали старту | значення секрету в `input_value` | перевірка у валідаторі з власним повідомленням без значення |
| значення з `$` без лапок у `.env` для Compose | Compose обрізає рядок | одинарні лапки |
| `.env` у git | секрети в історії назавжди | `.env` у `.gitignore`, у репозиторії — `.env.example` |

## Безпека { #security }

- **`.env` — лише локально.** У репозиторії — `.env.example` без значень (як у News Hub). Секрет, що потрапив у git, вважається скомпрометованим: його змінюють, а не видаляють з історії.
- **`SecretStr` захищає від випадкового друку, не від доступу.** Будь-який код процесу може викликати `get_secret_value()`. Захищає від журналів, `repr` у трасуваннях, `/debug`-ендпоінтів, але не від зловмисного коду.
- **Текст `ValidationError` при старті може містити секрет.** Для секретів з обмеженнями — валідатор з повідомленням без значення.
- **Порівняння секретів — `hmac.compare_digest`**, а не `!=`: звичайне порівняння зупиняється на першому відмінному символі, і час відповіді підказує, скільки символів збіглося.
- **Змінні середовища видно** в `docker inspect`, `/proc/<pid>/environ`, у дочірніх процесах. Для критичних секретів — `secrets_dir` з файлами, доступними лише процесу.

## Підсумок { #summary }

1. **Джерела мають чіткий порядок**: аргументи → змінні середовища → `.env` → `secrets_dir` → значення за замовчуванням. Перемагає перше знайдене.
2. **Fail fast.** Погане значення зупиняє старт з назвою поля, а не стає мовчки значенням за замовчуванням.
3. **`BaseSettings` забороняє чужі ключі в `.env`** за замовчуванням. Для спільного з Compose `.env` — `dotenv_filtering="match_prefix"`.
4. **`SecretStr` ховає значення від друку**, але не в тексті помилки, якщо значення не пройшло перевірку. Пароль усередині звичайного рядка не захищений.
5. **`env_file` — від поточної папки**, `$` у `.env` читають два парсери по-різному, а налаштування створюють один раз на процес.

## Перевір себе { #questions }

1. У якому порядку `pydantic-settings` шукає значення поля?
2. Чому `Settings()` падає з `extra_forbidden`, якщо в `.env` є `DOCKER_PORT`? Як виправити, не втративши перевірку одруківок?
3. Що повертає `str(settings.jwt_secret)` і як отримати справжнє значення?
4. Як секрет може потрапити в журнал, навіть якщо поле — `SecretStr`?
5. Чому `env_file=".env"` іноді «не працює»?
6. Чому `Settings()` не створюють у кожному запиті?
7. Чим відрізняється обробка `$` у `.env` у pydantic-settings і Docker Compose?

??? success "Відповіді"

    1. Аргументи `Settings(...)` (а з `cli_parse_args` — ще вище CLI), змінні середовища, `.env`, `secrets_dir`, значення за замовчуванням.
    2. У `BaseSettings` `extra="forbid"` за замовчуванням, і це стосується ключів з `.env`. `dotenv_filtering="match_prefix"` бере з `.env` лише ключі з префіксом.
    3. `"**********"`; справжнє — `get_secret_value()`.
    4. Через текст `ValidationError` при старті: `input_value` містить значення, яке не пройшло перевірку.
    5. Шлях відносний до поточної папки процесу, а не до модуля; файл мовчки не знаходиться.
    6. Кожне створення читає змінні середовища й файли; один екземпляр на процес — через `lru_cache` або `settings_cached()`.
    7. pydantic-settings (python-dotenv) лишає `$2b` як є, але підставляє `${ІМ'Я}` навіть в одинарних лапках; Compose підставляє і `$ІМ'Я`, тож хеш bcrypt без лапок обрізається.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Порядок джерел { #reference-priority }

| Місце | Джерело | Типове використання |
|---|---|---|
| 0 | аргументи командного рядка (лише з `cli_parse_args=True`) | утиліти командного рядка |
| 1 | аргументи `Settings(...)` | тести |
| 2 | змінні середовища | сервер, Compose, CI |
| 3 | файл `.env` | розробка на ноутбуці |
| 4 | `secrets_dir` | Docker/Kubernetes secrets |
| 5 | значення за замовчуванням | усе, що не задано |

### `SettingsConfigDict` { #reference-config }

| Параметр `SettingsConfigDict` | Що робить |
|---|---|
| `env_prefix="APP_"` | поле `database_url` читається зі змінної `APP_DATABASE_URL` |
| `env_file=".env"` | файл dotenv; шлях — **відносно поточної папки**, а не модуля |
| `secrets_dir="/run/secrets"` | кожен файл — одне значення (Docker/Kubernetes secrets) |
| `env_nested_delimiter="__"` | `APP_DB__HOST` → `settings.db.host` |
| `case_sensitive` | за замовчуванням `False`: `app_database_url` теж підходить |
| `extra` | за замовчуванням **`"forbid"`** — на відміну від `BaseModel`, де `"ignore"` |
| `dotenv_filtering="match_prefix"` | з `.env` брати лише ключі з префіксом (pydantic-settings ≥ 2.14) |

### Типові помилки { #reference-mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `from pydantic import BaseSettings` | `PydanticImportError` у Pydantic 2 | `pip install pydantic-settings`; `from pydantic_settings import BaseSettings` |
| спільний `.env` для Compose і застосунку з `extra` за замовчуванням | `extra_forbidden` при старті | `dotenv_filtering="match_prefix"` або `extra="ignore"` |
| `env_file=".env"` | залежить від папки запуску; мовчки не знаходиться | шлях від `__file__` |
| `Settings()` у кожному запиті | читання файлів на кожен запит | `@lru_cache` або `settings_cached()` |
| `str(settings.secret)` для підключення | `"**********"` замість пароля | `get_secret_value()` |
| пароль у `database_url: str` | надрукується з `print(settings)` | `SecretStr` для адреси або пароля |
| `min_length` на `SecretStr` і журнали старту | значення секрету в `input_value` | перевірка у валідаторі з власним повідомленням без значення |
| значення з `$` без лапок у `.env` для Compose | Compose обрізає рядок | одинарні лапки |
| `.env` у git | секрети в історії назавжди | `.env` у `.gitignore`, у репозиторії — `.env.example` |

Вивід `settings_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4 і pydantic-settings 2.16.4: він збігається з наведеним у розділі.

## Що далі { #next }

[Pydantic ConfigDict: extra forbid, frozen, from_attributes](config_dict.md) — `extra="forbid"` ми вже зустріли в `BaseSettings`; тепер — усі головні налаштування моделі й чим вони захищають від масового присвоєння.

**Джерела:** Pydantic — [Settings Management](https://docs.pydantic.dev/latest/concepts/pydantic_settings/) (розділи «Field value priority», «Dotenv (.env) support», «Secrets», «Parsing environment variable values»), [Types — SecretStr](https://docs.pydantic.dev/latest/api/types/#pydantic.types.SecretStr); FastAPI — [Settings and Environment Variables](https://fastapi.tiangolo.com/advanced/settings/); [Docker Compose — Interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/); [The Twelve-Factor App — Config](https://12factor.net/config).
