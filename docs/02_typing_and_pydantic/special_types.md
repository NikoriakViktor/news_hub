---
title: "Pydantic HttpUrl, EmailStr і datetime: як перевіряти"
description: "Як перевірити URL, email і дату в Pydantic: HttpUrl і перетворення на str, EmailStr, AwareDatetime з часовим поясом, запис у базу і чому SQLite губить пояс."
---

# Pydantic HttpUrl, EmailStr і datetime: як перевіряти

**Коротко.** Для адреси є тип `HttpUrl`, для пошти – `EmailStr`, для моменту часу з поясом – `AwareDatetime`. `HttpUrl` повертає об'єкт, а не рядок, тому в базу записуй `str(url)`. Ці типи перевіряють лише формат: чи адреса безпечна й чи пошта справді існує, вони не знають.

> **Що ти винесеш з цього розділу.** Ти знатимеш, що адреса, email і момент часу — не просто рядки, і які типи Pydantic перевіряють їхню будову. Ти побачиш на запусках, що `HttpUrl` — це не `str`, чому він не порівнюється з рядком і не лягає в базу, і як SQLite губить часовий пояс. І ти знатимеш, від чого ці типи **не** захищають.

## Історія: адреса, яка перестала бути рядком { #story }

Олена зберігає в нотатках рецепти й просить поле для посилання: «щоб натиснути й відкрити». Дмитро додає в нотатку поле `link`, спершу звичайний `str`. За тиждень там лежить що завгодно: `"посилання потім"`, `"ftp://old.example"`, порожній рядок.

Дмитро вирішує навести лад і змінює тип поля на `HttpUrl` — «лише справжні адреси http і https». Перевірка запрацювала. Але за день зламалося три речі:

1. Збереження в базу падає з `ProgrammingError`.
2. Перевірка `if note.link == "https://example.com/"` більше ніколи не спрацьовує, навіть для цієї самої адреси.
3. Тарас шле `https://Example.COM`, а в базі опиняється `https://example.com/` — «ти змінюєш мої дані!»

А ще Дмитро заодно змінив `created_at` на `AwareDatetime` — «лише час з поясом». На продакшні з PostgreSQL усе працює, а тести на SQLite дають `500`.

Чому зміна типу зламала код, який з типом нічого не робив? Розгадку отримаєш [наприкінці](#solution), і до неї ти дійдеш сам.

## Крок 1. Ідея: картка замість напису { #idea }

Уяви адресу, написану від руки на конверті: «вул. Шевченка 5, Київ». Це просто рядок. Чи правильна адреса, що в ній місто, а що вулиця — треба вгадувати.

Тепер уяви, що пошта переписала цю адресу на **картку з полями**: місто — «Київ», вулиця — «Шевченка», будинок — «5». З карткою зручно: місто видно одразу, і пошта ще й записала його в стандартному вигляді. Але картка — вже не рядок. Її не можна просто «порівняти» з написом на іншому конверті. І її не можна вклеїти в бланк, де є лише одна графа «адреса»: спершу її треба знову переписати в рядок.

З часом ще цікавіше. «Зустрінемось о 12:00» — о 12:00 де? У Києві й у Лондоні це різні моменти. Без часового поясу «12:00» — не момент, а лише показ годинника десь.

??? question "Подумай: якщо Pydantic перетворює рядок `"https://Example.COM"` на «картку» з полями, що це означає для коду, який далі порівнює адресу з рядком чи записує її в базу?"
    Код отримує вже не рядок, а об'єкт. Порівняння з рядком дасть `False`, а драйвер бази не знатиме, що з цим об'єктом робити. Перед порівнянням і записом картку треба знову перетворити на рядок: `str(url)`. Саме це й зламалося в історії.

## Крок 2. Ментальна модель: що приймає і що повертає кожен тип { #mental-model }

Адреса, email і момент часу приходять рядками, але рядком не є. Адреса має схему, хост, порт; у email — домен, який можна перевірити; час без часового поясу — це не момент, а «12:00 десь». Pydantic має для цього типи, які перевіряють формат і дають структурований об'єкт. Цей об'єкт уже не рядок. Він не порівнюється з рядком, не лягає в `json.dumps` і в колонку SQLite. А час із поясом база може зберегти без поясу.

Кілька слів, які знадобляться:

- **Схема** — початок адреси до `://`: `http`, `https`, `ftp`, `file`.
- **Хост** — ім'я сервера: `www.recipes.example`. **Порт** — номер «дверей» на сервері: для `https` за замовчуванням 443.
- **Aware datetime** («обізнаний») — час з часовим поясом: `12:00+02:00`. **Naive datetime** («наївний») — без поясу: просто `12:00`.
- **Unix-час** — кількість секунд від 1 січня 1970 року за UTC. UTC — всесвітній час без зсуву.

Ось шість типів, про які цей розділ:

| Тип | Приймає | Повертає | У JSON Schema |
|---|---|---|---|
| `HttpUrl` | лише `http`/`https`, з хостом; до 2083 символів | об'єкт `HttpUrl` (не `str`): `.scheme`, `.host`, `.port`, `.path`, `.query` | `string`, `format: uri` |
| `AnyUrl` | будь-яку схему: `ftp`, `file`, `redis`… | об'єкт `AnyUrl` | `string`, `format: uri` |
| `EmailStr` | адресу, яку пропускає бібліотека `email-validator` | `str`, з доменом у нижньому регістрі | `string`, `format: email` |
| `datetime` | ISO 8601 з поясом або без, Unix-час | `datetime`, aware або naive — як прийшло | `string`, `format: date-time` |
| `AwareDatetime` | лише з поясом (`Z`, `+02:00`) або Unix-час | aware `datetime` | так само |
| `NaiveDatetime` | лише без поясу | naive `datetime` | так само |

Прочитаймо таблицю по колонках:

- **«Приймає»** — що пройде перевірку на вході. `HttpUrl` суворіший за `AnyUrl`: лише дві схеми. `AwareDatetime` суворіший за `datetime`: лише з поясом.
- **«Повертає»** — що опиниться в полі моделі. Зверни увагу: `HttpUrl` повертає **об'єкт**, а `EmailStr` — звичайний **рядок**.
- **«У JSON Schema»** — як тип описано в `/docs`. `format` — підказка клієнту, що це за рядок: адреса, email, дата.

ISO 8601 — міжнародний формат дати й часу: `2026-11-11T12:00:00+02:00`.

`EmailStr` потребує окремого пакета: `pip install "pydantic[email]"` (або `email-validator`).

## Крок 3. `HttpUrl` і `AnyUrl` { #url }

Приклад — [`examples/pydantic_v2/types_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/pydantic_v2/types_demo.py). Скрипт перевіряє вісім рядків обома типами через `TypeAdapter` — «модель без моделі», яка перевіряє один тип:

```python title="types_demo.py (фрагмент)"
for value in ("https://Example.COM", "https://example.com/a b?q=1#top", "http://127.0.0.1:8080/admin",
              "http://user:pass@example.com", "ftp://example.com/file", "file:///etc/passwd", "not-a-valid-url",
              "https://пример.укр/"):
    print(f"   {value!r:36} HttpUrl: {check(HttpUrl, value)}")
    print(f"   {'':36} AnyUrl:  {check(AnyUrl, value)}")
```

??? question "Подумай: які з восьми адрес пройдуть `HttpUrl`? Чи пропустить він `http://127.0.0.1:8080/admin` — адресу «на цей самий сервер»? А `file:///etc/passwd`?"
    ```text
    --- 1. HttpUrl і AnyUrl
       'https://Example.COM'                HttpUrl: https://example.com/                   (HttpUrl)
                                            AnyUrl:  https://example.com/                   (AnyUrl)
       'https://example.com/a b?q=1#top'    HttpUrl: https://example.com/a%20b?q=1#top      (HttpUrl)
                                            AnyUrl:  https://example.com/a%20b?q=1#top      (AnyUrl)
       'http://127.0.0.1:8080/admin'        HttpUrl: http://127.0.0.1:8080/admin            (HttpUrl)
                                            AnyUrl:  http://127.0.0.1:8080/admin            (AnyUrl)
       'http://user:pass@example.com'       HttpUrl: http://user:pass@example.com/          (HttpUrl)
                                            AnyUrl:  http://user:pass@example.com/          (AnyUrl)
       'ftp://example.com/file'             HttpUrl: ✗ url_scheme: URL scheme should be 'http' or 'https'
                                            AnyUrl:  ftp://example.com/file                 (AnyUrl)
       'file:///etc/passwd'                 HttpUrl: ✗ url_scheme: URL scheme should be 'http' or 'https'
                                            AnyUrl:  file:///etc/passwd                     (AnyUrl)
       'not-a-valid-url'                    HttpUrl: ✗ url_parsing: Input should be a valid URL, relative URL without a base
                                            AnyUrl:  ✗ url_parsing: Input should be a valid URL, relative URL without a base
       'https://пример.укр/'                HttpUrl: https://xn--e1afmkfd.xn--j1amh/        (HttpUrl)
                                            AnyUrl:  https://xn--e1afmkfd.xn--j1amh/        (AnyUrl)
    ```

    `HttpUrl` відхилив лише `ftp`, `file` і рядок без схеми. `127.0.0.1` (це адреса самого сервера) і адреса з логіном та паролем пройшли.

**Адресу нормалізовано**: хост у нижньому регістрі, `/` після хоста, пробіл → `%20`, кириличний домен → punycode. `str(url)` може не збігатися з тим, що надіслав клієнт. Це важливо, якщо адреса — ключ унікальності в базі: `https://Example.COM` і `https://example.com/` стануть однаковими, і це добре. Але порівнювати треба вже нормалізовані адреси.

**Нормалізація** — зведення адреси до одного стандартного вигляду, щоб однакові адреси й записувались однаково. **Punycode** — спосіб записати домен з не-латинськими літерами лише латиницею: `пример.укр` → `xn--e1afmkfd.xn--j1amh`. Саме так домен іде мережею.

**`HttpUrl` перевіряє формат, а не безпеку.** `http://127.0.0.1:8080/admin` і `user:pass@` пройшли. Якщо сервер сам завантажує адресу від клієнта, `HttpUrl` від SSRF не захищає: потрібна перевірка хоста й IP після DNS (у складнішому проєкті, News Hub, це робить `safe_fetch.py`, [крок 8](../tutorials/08_security/index.md)). `AnyUrl` пропускає ще й `file://` — для адрес від користувача він не підходить.

**SSRF** (server-side request forgery, підробка запиту від сервера) — атака, коли зловмисник змушує сервер звернутися за адресою, до якої сам зловмисник дістатися не може: до внутрішньої адмінки, бази чи служби метаданих хмари.

## Крок 4. Що повертає `HttpUrl` { #url-object }

Тепер подивимось, що лежить у полі після перевірки. Скрипт перевіряє адресу `https://www.recipes.example/soups/borsch.html?utm=1` і друкує її частини.

??? question "Подумай: `isinstance(url, str)` — `True` чи `False`? І що дасть `url == 'https://www.recipes.example/soups/borsch.html?utm=1'` — порівняння з **тим самим** рядком?"
    ```text
    --- 2. що всередині HttpUrl
       isinstance(url, str)=False scheme=https host=www.recipes.example port=443 path=/soups/borsch.html query=utm=1
       url == 'https://www.recipes.example/soups/borsch.html?utm=1': False | str(url) == ...: True
    ```

    Не рядок. І не дорівнює навіть тому самому рядку. А `str(url)` — дорівнює.

- **Не рядок.** У Pydantic 2.0–2.9 це був `pydantic_core.Url`, з 2.10 — клас `pydantic.networks.HttpUrl`. У Pydantic 1 `HttpUrl` був підкласом `str`, тож код міграції, що робив `url.startswith(...)`, ламається.
- **Частини адреси — готові атрибути**: `url.host`, `url.port` (443 для https, навіть якщо не вказано). Тому у власних перевірках порівнюй `url.host`, а не рядок.
- **`url == "https://..."` — завжди `False`**, навіть для тієї самої адреси. Порівнюй `str(url)`.

## Крок 5. Серіалізація і база { #serialize }

**Серіалізація** — перетворення об'єкта на щось, що можна зберегти чи передати: рядок JSON, рядок для бази. Модель `NoteLink` має одне поле `link: HttpUrl`. Скрипт пакує її різними способами, а потім пробує записати адресу в таблицю SQLite:

```python title="types_demo.py (фрагмент)"
class NoteRow(Base):
    __tablename__ = "notes"
    id: Mapped[int] = mapped_column(primary_key=True)
    link: Mapped[str] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
```

Колонка `created_at` оголошена «з часовим поясом»: `DateTime(timezone=True)`. Скрипт записує туди `2026-11-11T12:00:00+02:00` і читає назад.

??? question "Подумай: `json.dumps(note.model_dump())` спрацює? А `NoteRow(link=note.link)` у базу? І що повернеться з SQLite в `created_at`?"
    ```text
    --- 3. серіалізація
       model_dump(): {'link': HttpUrl('https://example.com/')}
       model_dump(mode='json'): {'link': 'https://example.com/'}
       json.dumps(model_dump()): Object of type HttpUrl is not JSON serializable
       json.dumps(..., default=str): {"link": "https://example.com/"}
    --- 4. у базу
       link=note.link: ProgrammingError (sqlite3.ProgrammingError) Error binding parameter 1: type 'HttpUrl' is not supported
       link=str(note.link): 'https://example.com/'; created_at з SQLite: datetime.datetime(2026, 11, 11, 12, 0)
    ```

    `json.dumps` і база падають на об'єкті `HttpUrl`. А час повернувся **без** `+02:00`, хоча колонка «з поясом».

`default=str` у `json.dumps` означає «якщо не знаєш, як записати об'єкт, візьми `str(об'єкт)`». Працює, але легко забути. Ось куди і як віддавати адресу:

| Куди | Як |
|---|---|
| відповідь FastAPI | нічого робити не треба — FastAPI перетворить сам |
| словник для JSON (Redis, черга) | `model_dump(mode="json")` або `model_dump_json()` |
| колонка бази | `str(url)` — драйвер не знає типу `HttpUrl` |
| у коді, що чекає рядок (`httpx.get`, логування) | `str(url)` |

**Драйвер бази** — бібліотека, яка передає значення з Python у базу. Він знає рядки, числа, дати, але не знає `HttpUrl`.

**SQLite губить часовий пояс.** `DateTime(timezone=True)` у SQLite зберігає рядок без поясу. Записали `12:00+02:00` — прочитали naive `12:00`, і вже не відомо, чи це 12:00 за Києвом, чи за UTC. PostgreSQL (`timestamptz`) зберігає момент і повертає aware `datetime`: `asyncpg` в UTC, `psycopg` у часовому поясі сесії.

## Розгадка історії: перші три поломки { #solution }

Повернімось до Дмитра. Четверту поломку — `500` на SQLite — розберемо в [кроці 8](#aware-response), коли дійдемо до часу.

??? question "Подумай: чому зміна типу на `HttpUrl` зламала базу, порівняння і «змінила дані» Тараса?"
    Причина одна: `HttpUrl` повертає **не рядок**, а нормалізований об'єкт-«картку».

    1. **База.** Драйвер SQLite не знає типу `HttpUrl` — `ProgrammingError`. Виправлення: `NoteRow(link=str(note.link))`.
    2. **Порівняння.** Об'єкт `HttpUrl` не дорівнює жодному рядку. Виправлення: `str(note.link) == "https://example.com/"`, а ще краще — порівнювати частини: `note.link.host == "example.com"`.
    3. **«Змінені» дані.** Це нормалізація: `https://Example.COM` і `https://example.com/` — одна й та сама адреса. Це на краще: тепер одна адреса не лежатиме в базі у двох різних записах. Але і в коді, і в базі порівнювати треба вже нормалізовані адреси.

Тобто в моделі нотатки лишається `link: HttpUrl`, а в рядок бази йде `str(note.link)`.

## Крок 6. `EmailStr` { #email }

Email має свою будову: частина до `@` і домен після. `EmailStr` перевіряє її за допомогою бібліотеки `email-validator`. Скрипт пробує п'ять адрес.

??? question "Подумай: що станеться з `Olena@Example.COM`? І чи пройде адреса кирилицею `олена@приклад.укр`?"
    ```text
    --- 5. EmailStr
       'Olena@Example.COM'      Olena@example.com                      (str)
       'olena@localhost'        ✗ value_error: value is not a valid email address: The part after the @-sig
       'not-an-email'           ✗ value_error: value is not a valid email address: An email address must ha
       'olena.@example.com'     ✗ value_error: value is not a valid email address: An email address cannot 
       'олена@приклад.укр'      олена@приклад.укр                      (str)
    ```

    Домен став малими літерами, а `Olena` — ні. Кирилична адреса пройшла. Повідомлення обрізані скриптом до 60 символів.

- Повертає звичайний `str`, на відміну від `HttpUrl`.
- **Домен — у нижньому регістрі, а частина до `@` — як була.** Для унікальності користувачів цього мало: `Olena@example.com` і `olena@example.com` — різні рядки. Зазвичай email зберігають у нижньому регістрі цілком і порівнюють так само.
- `localhost` і інші службові домени відхиляються. Кириличні адреси приймаються.
- Тип помилки — загальний `value_error`, а не окремий код.
- `EmailStr` перевіряє формат, а не те, що поштова скринька існує. Це перевіряє лише лист із підтвердженням.

## Крок 7. `datetime`, `AwareDatetime`, `NaiveDatetime` { #datetime }

Тепер час. Скрипт перевіряє чотири значення трьома типами: час з поясом `+02:00`, час з `Z` (UTC), час без поясу і Unix-час `1700000000`.

??? question "Подумай: `"2026-11-11T12:00:00"` — без поясу. Що з ним зробить кожен з трьох типів? А з Unix-часом?"
    ```text
    --- 6. datetime, AwareDatetime, NaiveDatetime
       '2026-11-11T12:00:00+02:00'  datetime: 2026-11-11 12:00:00+02:00              (datetime)
                                    Aware:    2026-11-11 12:00:00+02:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
       '2026-11-11T12:00:00Z'       datetime: 2026-11-11 12:00:00+00:00              (datetime)
                                    Aware:    2026-11-11 12:00:00+00:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
       '2026-11-11T12:00:00'        datetime: 2026-11-11 12:00:00                    (datetime)
                                    Aware:    ✗ timezone_aware: Input should have timezone info
                                    Naive:    2026-11-11 12:00:00                    (datetime)
       1700000000                   datetime: 2023-11-14 22:13:20+00:00              (datetime)
                                    Aware:    2023-11-14 22:13:20+00:00              (datetime)
                                    Naive:    ✗ timezone_naive: Input should not have timezone info
    ```

    Звичайний `datetime` прийняв усе. `AwareDatetime` відхилив час без поясу, `NaiveDatetime` — усе з поясом. Unix-час завжди в UTC, тож він «aware».

- **`datetime` приймає обидва варіанти**, і в коді змішуються aware і naive. Порівняння таких значень — `TypeError: can't compare offset-naive and offset-aware datetimes`.
- **`AwareDatetime` на вході** змушує клієнта вказати пояс. Unix-час — завжди UTC, тож проходить.
- Пояс зберігається як прийшов (`+02:00`). Перед записом і порівнянням зручно привести до UTC: `value.astimezone(timezone.utc)`.

Перевіримо перший пункт:

```python
from datetime import datetime

aware = datetime.fromisoformat("2026-11-11T12:00:00+02:00")
naive = datetime.fromisoformat("2026-11-11T12:00:00")
try:
    print(aware < naive)
except TypeError as exc:
    print("TypeError:", exc)
```

```text
TypeError: can't compare offset-naive and offset-aware datetimes
```

Python відмовляється порівнювати: він не знає, у якому поясі «наївні» 12:00.

## Крок 8. `AwareDatetime` у відповіді, SQLite у базі { #aware-response }

Тепер четверта поломка з історії. Скрипт робить маршрут FastAPI, модель відповіді якого має `created_at: AwareDatetime`, а дані читає з SQLite.

??? question "Подумай: ти вже знаєш, що SQLite повертає час без поясу. Що отримає клієнт?"
    ```text
    --- 7. AwareDatetime у відповіді, а в базі SQLite
       500 Internal Server Error
       OpenAPI: {'type': 'string', 'maxLength': 2083, 'minLength': 1, 'format': 'uri', 'title': 'Link'} {'type': 'string', 'format': 'date-time', 'title': 'Created At'}
    ```

    `500`. Другий рядок — як ці поля виглядають у схемі OpenAPI: `HttpUrl` має межі довжини й `format: uri`, а час — `format: date-time`. Про пояс у схемі нічого немає.

Модель відповіді з `created_at: AwareDatetime` отримала з SQLite naive `datetime` → `ResponseValidationError` → `500`. На PostgreSQL той самий код працює. Тому, якщо тести йдуть на SQLite, а продакшн — на PostgreSQL, у моделі відповіді пишуть `created_at: datetime`: така відповідь працює з обома.

Це й розгадка четвертої поломки Дмитра. Помилка в **відповіді**, а не в запиті, тому це `500`, а не `422`. Виправлень два: `datetime` у моделі відповіді, або тести на тій самій базі, що й продакшн.

## Далі, у новинах { #news-hub }

У News Hub, складнішому проєкті книги, адреса — головне поле: кожна новина має посилання, а сервер сам завантажує сторінки. Ось де в News Hub працює кожен тип і як:

| Тип | Де | Як |
|---|---|---|
| `HttpUrl` | `NewsItem.url` ([крок 2](../tutorials/02_typing_pydantic/index.md)), `ScrapeRequest.pages` | валідатори перевіряють `url.host`; у базу — `str(item.url)` у `repository.py` |
| `DateTime(timezone=True)` | `scraped_at`, `analyzed_at`, `created_at` у `tables.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | PostgreSQL `timestamptz`; значення ставить база (`server_default=func.now()`) |
| `datetime` у відповіді | `NewsOut.scraped_at` | приймає і aware (PostgreSQL), і naive (SQLite у тестах) |
| `str` + `max_length` для адреси джерела | `SourceCreate.url` ([крок 8](../tutorials/08_security/index.md)) | перевірка — у `safe_fetch.py`: схема, хост, приватні IP після DNS |

Зверни увагу на останній рядок. Адресу джерела, яку сервер **сам завантажуватиме**, News Hub приймає як `str` і перевіряє окремо. `HttpUrl` тут дав би фальшиве відчуття безпеки.

## Пастки { #mistakes }

Кожна пастка тут — тип, від якого чекали більшого, ніж він дає. Спробуй передбачити наслідок.

### Справа 1: `HttpUrl` як захист { #ssrf }

Сервіс завантажує картинку за адресою від користувача. Розробник вважає: «поле `HttpUrl`, отже, адреса безпечна».

??? question "Подумай: які адреси з кроку 3 пройдуть, хоча їх завантажувати не можна?"
    `http://127.0.0.1:8080/admin` — адмінка на самому сервері. Так само пройде `http://169.254.169.254/` — служба метаданих хмари, де лежать ключі доступу. `HttpUrl` перевіряє формат, а не те, куди веде адреса.

    **Правило:** для адрес, які сервер завантажує сам, — перевірка хоста й IP після DNS, як `safe_fetch.py` у News Hub.

### Справа 2: `AnyUrl` для посилання від користувача { #anyurl }

Поле «посилання на ваш сайт» оголошено як `AnyUrl`, «щоб не обмежувати».

??? question "Подумай: що ще, крім сайтів, пропустить `AnyUrl`?"
    `file:///etc/passwd` — локальний файл сервера, і `ftp://`. Якщо щось потім відкриває це посилання, це дорога до читання файлів сервера.

    **Правило:** для адрес від користувача — `HttpUrl` + перевірка хоста.

### Справа 3: два акаунти на одну пошту { #email-case }

Унікальність користувачів перевіряють за полем `email: EmailStr`.

??? question "Подумай: користувач реєструється як `Olena@example.com`, а потім як `olena@example.com`. Скільки акаунтів буде?"
    Два. `EmailStr` переводить у нижній регістр лише домен, а `Olena` лишається як було. Для бази це різні рядки.

    **Правило:** зберігай email у нижньому регістрі цілком і порівнюй так само.

### Справа 4: `EmailStr` без пакета { #email-validator }

Розробник оголосив модель з `email: EmailStr`, але не встановив `email-validator`.

??? question "Подумай: коли саме з'явиться помилка — при першому запиті з email чи раніше?"
    Раніше — під час оголошення моделі, тобто вже під час імпорту модуля:

    ```text
    ImportError: email-validator is not installed, run `pip install 'pydantic[email]'`
    ```

    Перевірено на Pydantic 2.14.4 без пакета `email-validator`.

    **Правило:** `pip install "pydantic[email]"`.

### Усі пастки разом { #mistakes-summary }

Ось ці справи, а також пастки з кроків вище, — в одній таблиці:

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `HttpUrl` у колонку бази | `ProgrammingError: type 'HttpUrl' is not supported` | `str(url)` |
| `url == "https://..."` | завжди `False` | `str(url) == ...` |
| `url.startswith(...)` після міграції з Pydantic 1 | `AttributeError` | `str(url).startswith(...)` або `url.scheme`/`url.host` |
| `json.dumps(model.model_dump())` | `TypeError` на `HttpUrl`, `datetime` | `model_dump(mode="json")` |
| `HttpUrl` як захист від SSRF | `http://127.0.0.1/admin`, `http://169.254.169.254/` проходять | перевірка хоста й IP після DNS |
| `AnyUrl` для адрес від користувача | `file:///etc/passwd` проходить | `HttpUrl` + перевірка хоста |
| `EmailStr` без `email-validator` | `ImportError` під час оголошення моделі | `pip install "pydantic[email]"` |
| email як ключ унікальності без нормалізації | два акаунти `Olena@…` і `olena@…` | зберігати в нижньому регістрі |
| `AwareDatetime` у моделі відповіді з SQLite | `500` | `datetime` у відповіді, або тести на PostgreSQL |
| `datetime` на вході для часу подій | «12:00» без поясу трактується як час сервера | `AwareDatetime` на вході, UTC у базі |

## Безпека { #security }

Типи перевіряють форму, а не довіру. Ось що з цього випливає:

- **Валідація формату не дорівнює перевірці довіри.** `HttpUrl` не відрізняє `https://bank.example` від `https://bank.example.evil.com`. Для редиректів і завантажень — список дозволених хостів, порівняння `url.host`, а не підрядка.
- **`user:pass@` в адресі** — облікові дані, які потраплять у журнали. Якщо вони не потрібні, відхиляй адреси з `url.username`.
- **Нормалізація допомагає**: перевіряй уже нормалізований `url.host` (у нижньому регістрі, punycode), а не рядок від клієнта. Інакше `EXAMPLE.com` чи кириличний двійник домену обійдуть порівняння.
- **Час без поясу — джерело помилок у терміні дії**: токен, що «спливає о 12:00», спливе на дві години раніше чи пізніше залежно від поясу сервера.

## Підсумок { #summary }

1. **`HttpUrl` — не рядок, а нормалізований об'єкт** з частинами адреси. Порівнюй і записуй у базу `str(url)`, а перевіряй `url.host`.
2. **`HttpUrl` перевіряє формат, а не безпеку.** Від SSRF захищає лише перевірка хоста й IP. `AnyUrl` для користувачів не підходить.
3. **`EmailStr` — звичайний `str`** з доменом у нижньому регістрі. Для унікальності нормалізуй email цілком.
4. **`datetime` змішує час з поясом і без.** На вході — `AwareDatetime`, у базі — UTC.
5. **SQLite губить пояс.** Модель відповіді з `AwareDatetime` на SQLite дає `500`.

## Перевір себе { #questions }

1. Що повертає `HttpUrl` у Pydantic 2.14? А в Pydantic 1?
2. Чому `url == "https://example.com/"` дає `False`?
3. Як зберегти `HttpUrl` у колонку `String` бази?
4. Чи захищає `HttpUrl` від SSRF? Чому?
5. Що станеться з `created_at: AwareDatetime` у моделі відповіді, якщо база — SQLite?
6. Чим `AwareDatetime` відрізняється від `datetime` на вході?
7. Що `EmailStr` змінює в адресі, а що лишає?

??? success "Відповіді"

    1. Об'єкт класу `HttpUrl` з атрибутами `scheme`, `host`, `port`, `path`, `query` (до 2.10 — `pydantic_core.Url`); у Pydantic 1 — підклас `str`.
    2. Об'єкт `HttpUrl` не дорівнює рядку; порівнювати треба `str(url)`.
    3. `str(url)`.
    4. Ні: перевіряє лише схему й формат; `127.0.0.1`, приватні й службові адреси проходять.
    5. SQLite поверне naive `datetime`, перевірка відповіді впаде, клієнт отримає `500`.
    6. `datetime` приймає час і з поясом, і без; `AwareDatetime` вимагає пояс (або Unix-час).
    7. Домен переводить у нижній регістр; частину до `@` лишає як є.

## Довідка { #reference }

Копії таблиць з розділу для швидкого пошуку.

### Типи { #reference-types }

| Тип | Приймає | Повертає | У JSON Schema |
|---|---|---|---|
| `HttpUrl` | лише `http`/`https`, з хостом; до 2083 символів | об'єкт `HttpUrl` (не `str`): `.scheme`, `.host`, `.port`, `.path`, `.query` | `string`, `format: uri` |
| `AnyUrl` | будь-яку схему: `ftp`, `file`, `redis`… | об'єкт `AnyUrl` | `string`, `format: uri` |
| `EmailStr` | адресу, яку пропускає бібліотека `email-validator` | `str`, з доменом у нижньому регістрі | `string`, `format: email` |
| `datetime` | ISO 8601 з поясом або без, Unix-час | `datetime`, aware або naive — як прийшло | `string`, `format: date-time` |
| `AwareDatetime` | лише з поясом (`Z`, `+02:00`) або Unix-час | aware `datetime` | так само |
| `NaiveDatetime` | лише без поясу | naive `datetime` | так само |

### Куди і як віддавати `HttpUrl` { #reference-serialize }

| Куди | Як |
|---|---|
| відповідь FastAPI | нічого робити не треба — FastAPI перетворить сам |
| словник для JSON (Redis, черга) | `model_dump(mode="json")` або `model_dump_json()` |
| колонка бази | `str(url)` — драйвер не знає типу `HttpUrl` |
| у коді, що чекає рядок (`httpx.get`, логування) | `str(url)` |

### Типові помилки { #mistakes-table }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `HttpUrl` у колонку бази | `ProgrammingError: type 'HttpUrl' is not supported` | `str(url)` |
| `url == "https://..."` | завжди `False` | `str(url) == ...` |
| `url.startswith(...)` після міграції з Pydantic 1 | `AttributeError` | `str(url).startswith(...)` або `url.scheme`/`url.host` |
| `json.dumps(model.model_dump())` | `TypeError` на `HttpUrl`, `datetime` | `model_dump(mode="json")` |
| `HttpUrl` як захист від SSRF | `http://127.0.0.1/admin`, `http://169.254.169.254/` проходять | перевірка хоста й IP після DNS |
| `AnyUrl` для адрес від користувача | `file:///etc/passwd` проходить | `HttpUrl` + перевірка хоста |
| `EmailStr` без `email-validator` | `ImportError` під час оголошення моделі | `pip install "pydantic[email]"` |
| email як ключ унікальності без нормалізації | два акаунти `Olena@…` і `olena@…` | зберігати в нижньому регістрі |
| `AwareDatetime` у моделі відповіді з SQLite | `500` | `datetime` у відповіді, або тести на PostgreSQL |
| `datetime` на вході для часу подій | «12:00» без поясу трактується як час сервера | `AwareDatetime` на вході, UTC у базі |

### Далі, у новинах { #news-hub-table }

| Тип | Де | Як |
|---|---|---|
| `HttpUrl` | `NewsItem.url` ([крок 2](../tutorials/02_typing_pydantic/index.md)), `ScrapeRequest.pages` | валідатори перевіряють `url.host`; у базу — `str(item.url)` у `repository.py` |
| `DateTime(timezone=True)` | `scraped_at`, `analyzed_at`, `created_at` у `tables.py` ([крок 3](../tutorials/03_sqlalchemy_alembic/index.md)) | PostgreSQL `timestamptz`; значення ставить база (`server_default=func.now()`) |
| `datetime` у відповіді | `NewsOut.scraped_at` | приймає і aware (PostgreSQL), і naive (SQLite у тестах) |
| `str` + `max_length` для адреси джерела | `SourceCreate.url` ([крок 8](../tutorials/08_security/index.md)) | перевірка — у `safe_fetch.py`: схема, хост, приватні IP після DNS |

Вивід `types_demo.py` перевірено 2026-12-24 на Pydantic 2.14.4, FastAPI 0.168.4 і SQLAlchemy 2.1.10.

## Що далі { #next }

У цьому розділі помилки перевірки з'являлися як короткі рядки: `url_scheme`, `timezone_aware`, `value_error`. А що всередині кожної такої помилки, і як показати її людині, а не лише програмі? Це — [Pydantic ValidationError: як прочитати і показати помилку](validation_error.md).

**Джерела:** Pydantic — [Network Types](https://docs.pydantic.dev/latest/api/networks/), [Pydantic Types — AwareDatetime, NaiveDatetime](https://docs.pydantic.dev/latest/api/types/#pydantic.types.AwareDatetime), [Standard Library Types — datetime](https://docs.pydantic.dev/latest/api/standard_library_types/#datetimedatetime), [Changelog v2.10](https://github.com/pydantic/pydantic/releases/tag/v2.10.0); [email-validator](https://github.com/JoshData/python-email-validator); [SQLAlchemy — DateTime](https://docs.sqlalchemy.org/en/20/core/type_basics.html#sqlalchemy.types.DateTime); [OWASP — SSRF Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).
