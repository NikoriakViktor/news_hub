---
title: "requirements.txt: як перевірити мінімальні версії бібліотек"
description: "Чи працює проєкт на версіях, які дозволяє requirements.txt: запуск тестів з uv lowest-direct на старому Python і помилка, яку показала стара бібліотека."
---

# requirements.txt: як перевірити мінімальні версії бібліотек

**Коротко.** Рядок `beautifulsoup4>=4.12` обіцяє, що код працює і на версії 4.12, але `pip` ставить найновішу, тож це ніхто не перевіряє. Створи окреме середовище командою `uv pip install --resolution lowest-direct -r requirements.txt` і запусти в ньому тести. Якщо впали, виправ код або підніми межу.

> Крок 5 · розділ 7 з 7. Код: [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/requirements.txt), [`news_hub/parser.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/05_api_testing/news_hub/parser.py).
> Теорія: [Якість тестів: покриття, мутації, властивості](../../07_testing/quality.md); uv — [resolution strategies](https://docs.astral.sh/uv/concepts/resolution/#resolution-strategy).
> Приклади до розділу: [`examples/testing/step05/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/testing/step05) (`min_bounds.py`, `bs4_attr_list.py`).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, що рядок `beautifulsoup4>=4.12` у `requirements.txt` — це обіцянка, і її теж треба перевіряти. Ти збереш окреме середовище з **найнижчими** дозволеними версіями всіх залежностей на найстарішому підтримуваному Python і проженеш на ньому тести. Цей прогін знайде четверту помилку кроку: парсер падав на beautifulsoup4 4.12, яку дозволяє `requirements.txt`, — а на свіжих версіях помилки не видно взагалі.

## Задача { #task }

Покриття 99%, 92 тести зелені. Але зелені **на твоєму комп'ютері** — тобто на тих версіях бібліотек, які `pip` поставив сьогодні.

Подивись на `requirements.txt`:

```text title="requirements.txt (фрагмент)"
pydantic>=2.14
beautifulsoup4>=4.12
fastapi[standard]>=0.166          # max_body_size (0.164), Depends(scope="lifespan") (0.166); Python 3.11+
aiohttp>=3.10
sqlalchemy[asyncio]>=2.1.10  # 2.1.10: закрито SQL-ін'єкцію через назви колонок і мітки
```

`>=4.12` означає: «проєкт працює з beautifulsoup4 4.12 і новішими». Але `pip install -r requirements.txt` ставить **найновіші** версії, і всі тести досі ганялись лише на них.

??? question "Подумай: хто і коли встановить `news_hub` саме з beautifulsoup4 4.12, якщо `pip` завжди бере найновішу?"
    Будь-хто, у кого в тому самому середовищі є інший пакет з обмеженням зверху. Скажімо, старий внутрішній інструмент компанії вимагає `beautifulsoup4<4.13`. `pip` шукає версію, що задовольнить **обидва** пакети, і ставить 4.12 — бо `news_hub` сказав, що з нею працює. Так само буває з Docker-образом, де бібліотеку поставив системний пакетний менеджер, чи з `requirements.txt`, закріпленим (`==`) кілька місяців тому.

    Тобто нижня межа — не теорія. Це комбінація, яку хтось отримає, і ніхто її не перевіряв.

## Ідея: напис на коробці { #idea }

На коробці дитячого конструктора написано «для дітей від 6 років». Виробник тестує конструктор з восьмирічними — їм легко. Але обіцянка на коробці стосується шестирічних. Якщо деталі виявляться для них задрібними, батьки матимуть повне право сказати: «ви ж обіцяли».

| Конструктор | `news_hub` |
|---|---|
| «від 6 років» на коробці | `beautifulsoup4>=4.12` у `requirements.txt` |
| тестують з восьмирічними | тести на найновіших версіях |
| перевірити на шестирічних | прогін на найнижчих дозволених версіях |
| знайшли проблему — змінити деталі або напис | виправити код або підняти нижню межу |

## Спершу — простий Python { #plain-python }

Спершу просто подивимось, що обіцяно і що встановлено. Стандартна бібліотека вміє читати версії встановлених пакетів: `importlib.metadata.version("назва")`. Скрипт розбирає `requirements.txt` і порівнює (`examples/testing/step05/min_bounds.py`, з папки кроку: `python ../../examples/testing/step05/min_bounds.py`):

```python
import re
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path


def same(a: str, b: str) -> bool:
    """5 == 5.0 == 5.0.0: порівнюємо числа, доповнені нулями."""
    if not re.fullmatch(r"[0-9.]+", a):
        return False
    x, y = [int(n) for n in a.split(".")], [int(n) for n in b.split(".")]
    size = max(len(x), len(y))
    return x + [0] * (size - len(x)) == y + [0] * (size - len(y))


for line in Path("requirements.txt").read_text(encoding="utf-8").splitlines():
    match = re.match(r"([A-Za-z0-9_.-]+)(?:\[[^\]]*\])?>=([0-9.]+)", line.strip())
    if not match:
        continue
    name, lower = match.groups()
    try:
        installed = version(name)
    except PackageNotFoundError:
        installed = "—"
    mark = "=" if same(installed, lower) else "↑"
    print(f"{name:18} обіцяно >= {lower:8} встановлено {installed:8} {mark}")
```

```text title="звичайне середовище: pip install -r requirements.txt"
pydantic           обіцяно >= 2.14     встановлено 2.14.4   ↑
beautifulsoup4     обіцяно >= 4.12     встановлено 4.15.0   ↑
typing-extensions  обіцяно >= 4.16     встановлено 4.16.0   =
fastapi            обіцяно >= 0.166    встановлено 0.168.1  ↑
uvicorn            обіцяно >= 0.30     встановлено 0.58.0   ↑
aiohttp            обіцяно >= 3.10     встановлено 3.14.5   ↑
sqlalchemy         обіцяно >= 2.1.10   встановлено 2.1.10   =
asyncpg            обіцяно >= 0.29     встановлено 0.32.0   ↑
aiosqlite          обіцяно >= 0.20     встановлено 0.22.1   ↑
alembic            обіцяно >= 1.13     встановлено 1.20.1   ↑
redis              обіцяно >= 5.0.1    встановлено 8.2.1    ↑
fakeredis          обіцяно >= 2.26     встановлено 2.41.0   ↑
httpx              обіцяно >= 0.27     встановлено 0.29.0   ↑
httpx2             обіцяно >= 2.0      встановлено 2.18.1   ↑
pytest             обіцяно >= 8        встановлено 9.2.0    ↑
pytest-asyncio     обіцяно >= 0.24     встановлено 1.5.0    ↑
pytest-cov         обіцяно >= 5        встановлено 7.1.0    ↑
mypy               обіцяно >= 1.10     встановлено 2.4.1    ↑
```

Майже скрізь `↑`: встановлено новіше, ніж обіцяно (у тебе числа будуть свої — ті, що вийшли на день встановлення). Обіцянку «працює з 4.12» перевірено лише для 4.15. А redis — для 8.2 замість 5.0.1: між ними три мажорні версії.

??? question "Подумай: чому б просто не поставити старі версії вручну — `pip install beautifulsoup4==4.12.0 aiohttp==3.10.0 …`?"
    Можна, але це довго і крихко. Пакетів 18, і в кожного свої залежності: `pip install fastapi==0.166.0` потягне свою `starlette`, а `pydantic==2.14.0` вимагає певну `typing-extensions`. Руками легко зібрати комбінацію, яку `pip` відкине як несумісну, або забути один пакет. А ще цей список треба оновлювати щоразу, коли змінюється `requirements.txt`. Потрібен інструмент, який сам прочитає всі нижні межі й розв'яже залежності.

## Зміна: окреме середовище з найнижчими версіями { #lowest-env }

`pip` не вміє «встанови найнижчі дозволені версії». Це вміє [`uv`](https://docs.astral.sh/uv/) — швидкий менеджер пакетів Python, сумісний з `pip`. Прапорець `--resolution lowest-direct` бере мінімальні версії для **прямих** залежностей з `requirements.txt` (тих, що там записані), а їхні власні залежності розв'язує як звичайно.

??? question "Подумай: чому `lowest-direct`, а не `lowest` — найнижчі версії взагалі всього, включно з залежностями залежностей?"
    Бо за непрямі залежності відповідає не `news_hub`, а бібліотеки, які їх вимагають. FastAPI сам каже, з якою `starlette` він працює, — і найнижчу з дозволених ним `starlette` ніхто не тестував разом з найнижчою `pydantic`. `lowest` часто збирає комбінації, які ламаються не через твій код, а через чужі неточні межі. `lowest-direct` перевіряє саме те, що обіцяв **ти**: рядки твого `requirements.txt`.

Найстаріший Python, який має підтримувати проєкт, тут — 3.11 (`fastapi>=0.166` вимагає Python 3.11+). З папки `steps/05_api_testing`:

```bash
uv venv -p 3.11 ~/venvs/news_hub_min
VIRTUAL_ENV=~/venvs/news_hub_min uv pip install --resolution lowest-direct -r requirements.txt
~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider
```

Середовище створюємо поза репозиторієм: `.gitignore` проєкту ігнорує `.venv` і `venv/`, а будь-яку іншу назву — ні.

Що встановилось (`uv pip list`, скорочено):

```text
aiohttp           3.10.0
aiosqlite         0.20.0
alembic           1.13.0
beautifulsoup4    4.12.0
fakeredis         2.26.0
fastapi           0.166.0
httpx             0.27.0
httpx2            2.0.0
mypy              1.10.0
pydantic          2.14.0
pytest            8.2.0
pytest-asyncio    0.24.0
pytest-cov        5.0.0
redis             5.0.1
sqlalchemy        2.1.10
starlette         1.10.0
typing-extensions 4.16.0
uvicorn           0.30.0
```

А той самий `min_bounds.py` у цьому середовищі показує `=` майже скрізь:

```text title="середовище lowest-direct (фрагмент)"
fastapi            обіцяно >= 0.166    встановлено 0.166.0  =
pytest             обіцяно >= 8        встановлено 8.2.0    ↑
pytest-asyncio     обіцяно >= 0.24     встановлено 0.24.0   =
pytest-cov         обіцяно >= 5        встановлено 5.0.0    =
```

Виняток — `pytest 8.2.0` замість `8`: `pytest-asyncio 0.24` сам вимагає `pytest<9,>=8.2`. Отже, справжня нижня межа pytest у цьому проєкті — 8.2, хоч у файлі написано `pytest>=8`. А `starlette` — непряма залежність (через FastAPI), тож її версію вибрав FastAPI 0.166. Так само `typing-extensions` — 4.16, хоч у файлі колись стояло `>=4.12`: її вимагає Pydantic 2.14, і межу у файлі підняли до правди.

## Результат: четверта знахідка { #finding }

Тести кроку 5 на парсері кроку 4 (Python 3.11, beautifulsoup4 4.12.0):

```text
$ ~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider tests/unit/test_parser.py
E       TypeError: sequence item 0: expected str instance, NoneType found
E       TypeError: sequence item 0: expected str instance, NoneType found
FAILED tests/unit/test_parser.py::test_containers_strategy - TypeError: seque...
FAILED tests/unit/test_parser.py::test_description_equal_to_title_is_dropped_time_from_class
2 failed, 7 passed in 0.40s
```

На найновішій beautifulsoup4 ті самі тести зелені. Отже, різниця — у бібліотеці. Звузимо до одного методу, який викликає `_classes` (`examples/testing/step05/bs4_attr_list.py`):

```python
import bs4
from bs4 import BeautifulSoup

tag = BeautifulSoup("<p>x</p>", "html.parser").p
values = tag.get_attribute_list("class")
print("bs4", bs4.__version__, values)
try:
    print("join:", repr(" ".join(values)))
except TypeError as error:
    print("join: TypeError:", error)
print("join з if cls:", repr(" ".join(cls for cls in values if cls)))
```

??? question "Подумай: тег `<p>` без атрибута `class`. Що має повернути `get_attribute_list("class")` — порожній список чи щось інше?"
    Залежить від версії — і в цьому вся проблема. Один і той самий скрипт у двох середовищах:

    ```text title="beautifulsoup4 4.12.0"
    bs4 4.12.0 [None]
    join: TypeError: sequence item 0: expected str instance, NoneType found
    join з if cls: ''
    ```

    ```text title="beautifulsoup4 4.15.0"
    bs4 4.15.0 []
    join: ''
    join з if cls: ''
    ```

    beautifulsoup4 4.12 повертає `[None]` — список з одним `None`, а 4.15 — `[]`. `" ".join([None])` падає, бо `join` вміє склеювати лише рядки. `_classes` викликається для кожного тегу всередині контейнера новини, тож на справжній сторінці з тегом `<p>` без класу парсер падав би на bs4 4.12 — на версії, яку `requirements.txt` прямо дозволяє.

Покроково, що відбувається з тегом без класу в різних версіях:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. тег усередині newsline__item"]
        direction LR
        A1["p без атрибута class"]
    end
    subgraph S2 ["2. get_attribute_list('class')"]
        direction LR
        B1{"версія bs4"} -- "4.12" --> B2["[None]"]
        B1 -- "4.15" --> B3["[]"]
    end
    subgraph S3 ["3. крок 4: ' '.join(...)"]
        direction LR
        C1["[None] → TypeError"] ~~~ C2["[] → ''"]
    end
    subgraph S4 ["3'. крок 5: join з if cls"]
        direction LR
        D1["[None] → ''"] ~~~ D2["[] → ''"]
    end
    S1 --> S2 --> S3
    S2 --> S4

    class A1 step
    class B1 decision
    class B2 warning
    class B3 step
    class C1 error
    class C2,D1,D2 success
```

Є два способи дотримати обіцянку: виправити код або змінити обіцянку (підняти нижню межу до версії, де все працює).

??? question "Подумай: що краще тут — `beautifulsoup4>=4.13` у `requirements.txt` чи виправлення в `_classes`?"
    Виправлення в коді: воно крихітне (пропустити порожні значення), не залежить від версії і не звужує вибір для тих, кому потрібна 4.12. Підняти межу варто тоді, коли виправлення складне або стара версія має відому вразливість — як `sqlalchemy>=2.1.10` у цьому ж файлі, де нижню межу підняли саме через закриту SQL-ін'єкцію.

Виправлення, що працює на обох кінцях діапазону:

```diff title="news_hub/parser.py"
 def _classes(tag: Tag) -> str:
-    return " ".join(tag.get_attribute_list("class"))
+    # Тег без class: beautifulsoup4 4.12 дає [None] (join падав з TypeError), новіші — [] (крок 5)
+    return " ".join(cls for cls in tag.get_attribute_list("class") if cls)
```

З виправленням увесь набір на мінімальних версіях зелений:

```text
$ ~/venvs/news_hub_min/bin/python --version
Python 3.11.17
$ ~/venvs/news_hub_min/bin/python -m pytest -q -p no:cacheprovider
...
92 passed in 4.21s
```

Попереджень немає: на старіших нижніх межах (FastAPI 0.121, Pydantic 2.9) тут було два `PydanticDeprecatedSince20` з бібліотек під час побудови `/openapi.json`. Підняття меж до 0.166 і 2.14 прибрало і їх.

## Які набори перевіряти { #matrix }

Тепер у нас три набори, і кожен ловить своє:

| Набір | Що ловить | Перевірено для кроку 5 |
|---|---|---|
| Python 3.12, найновіші версії | звичайна робота | `92 passed` |
| Python 3.11, `--resolution lowest-direct` | обіцянки `>=` у `requirements.txt`, синтаксис новіших Python | `92 passed` |
| PostgreSQL 16 + Redis 7 (`TEST_DATABASE_URL`, `TEST_REDIS_URL`) | SQL конкретної бази, гонки ([межа фейку](fake_server.md#fakeredis-limit)) | `92 passed` |

??? question "Подумай: навіщо Python 3.11 у наборі з мінімальними версіями, якщо ти пишеш на 3.12?"
    Бо проєкт обіцяє працювати на 3.11 — це теж нижня межа, тільки для самої мови. На 3.12 легко ненароком написати те, чого 3.11 не розуміє: скажімо, новий синтаксис узагальнень `def first[T](items: list[T]) -> T` або оператор `type Alias = ...` з'явились лише в 3.12. На твоєму комп'ютері все зелене, а в того, хто ставить проєкт на 3.11, — `SyntaxError` ще до першого тесту.

Вручну ганяти три набори після кожної зміни ніхто не буде. У [кроці 12](../12_ci_cd/index.md) ці набори стануть матрицею CI, і кожен push перевірятиметься на всіх.

## Правило { #rule }

!!! tip "Правило"
    Нижня межа версії в `requirements.txt` — така сама обіцянка, як код: перевір її прогоном тестів на найнижчих версіях і найстарішому підтримуваному Python. Знайшов несумісність — виправ код так, щоб він працював на обох кінцях діапазону, або підніми нижню межу.

## Підсумок { #summary }

1. **`>=` — обіцянка**, і її отримає кожен, у кого інший пакет обмежує версію зверху.
2. **`pip` ставить найновіші версії**, тож звичайний прогін нижні межі не перевіряє.
3. **`uv pip install --resolution lowest-direct`** ставить найнижчі версії для рядків твого `requirements.txt`; окреме середовище — на найстарішому підтримуваному Python.
4. **Четверта знахідка:** beautifulsoup4 4.12 повертає `[None]` для тегу без `class`, і `_classes` падав з `TypeError`. Виправлення не залежить від версії.
5. **Три набори** — найновіші версії, найнижчі версії, справжні PostgreSQL і Redis — кожен ловить своє; у кроці 12 вони стануть матрицею CI.

## Перевір себе { #check }

1. Як може статися, що в когось встановиться саме нижня межа з `requirements.txt`?
2. Чим `--resolution lowest-direct` відрізняється від `lowest`?
3. Чому в середовищі з найнижчими версіями `pytest` — 8.2.0, хоча у файлі `pytest>=8`?
4. Що повертає `get_attribute_list("class")` для тегу без класу в beautifulsoup4 4.12 і 4.15?
5. Коли краще підняти нижню межу, а не виправляти код?

??? success "Відповіді"

    1. Інший пакет у тому самому середовищі обмежує версію зверху (`<4.13`), і `pip` бере найвищу версію, що задовольняє обидва, — нижню межу `news_hub`. Або середовище закріплене давно, або бібліотеку поставив системний пакетний менеджер.
    2. `lowest-direct` бере найнижчі версії лише для прямих залежностей (рядків твого `requirements.txt`), а непрямі розв'язує як звичайно. `lowest` знижує все, включно з чужими залежностями, і часто збирає комбінації, що ламаються не через твій код.
    3. `pytest-asyncio 0.24` вимагає `pytest>=8.2`. Справжня нижня межа визначається всіма обмеженнями разом, а не одним рядком.
    4. 4.12 — `[None]`, 4.15 — `[]`.
    5. Коли виправлення складне або стара версія має відому помилку чи вразливість, яку твій код не може обійти (як `sqlalchemy>=2.1.10`).

**Далі:** [Контрольна точка](checkpoint.md) — перевірка кроку, практика, самоперевірка. Чотири знахідки, 92 тести, три набори прогонів. Час перевірити, що все це працює у тебе, і закріпити на власному тесті.

**Офіційна документація:** [GitHub Actions: Workflow syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax) — `on`, `jobs`, `needs`, `permissions`; [Release Notes](https://fastapi.tiangolo.com/release-notes/) — зміни у версіях.
