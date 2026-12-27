---
title: "Як перевірити код від AI: рецензія тестами і чекліст"
description: "Як рецензувати код, написаний AI: питання «що буде, якщо», тест на кожну знахідку, три вади в коді із зеленими тестами, інша ОС і готовий чекліст."
---

# Як перевірити код від AI: рецензія тестами і чекліст

**Коротко.** Перевіряй код від AI питаннями «що буде, якщо»: дані порожні, поля немає, формат битий, інший часовий пояс чи операційна система. На кожну знахідку напиши тест, який падає на коді агента, і лише тоді виправляй. Найгірша помилка AI не падає, а дає правдоподібну неправду.

> Крок 6 · розділ 3 з 3. Код: [`tests/unit/test_pravda_review.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/tests/unit/test_pravda_review.py), [`news_hub/rss.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/rss.py), [`news_hub/models.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/news_hub/models.py), [`requirements.txt`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/06_ai_dev_tools/requirements.txt).
> Теорія: [Частина IX. AI-інструменти розробника](../../09_integrations/ai_dev_tools.md), [Частина IX. Інтеграції: AI, LLM, Telegram](../../09_integrations/README.md).

> **Що ти винесеш з цього розділу.** Ти навчишся рецензувати код, який написав агент, не «на око», а тестами: читати його з питанням «що буде, якщо…» і кожну знахідку записувати тестом, що падає на коді агента. Ти знайдеш три вади в коді, який пройшов усю специфікацію, зімітуєш Windows на Linux одним рядком і забереш із собою чекліст рецензії. А наприкінці — кейс більшого AI-проєкту, де десять вад не дали жодної помилки.

## Задача { #task }

Запуск B з [експерименту](two_prompts.md#run-b) зробив усі 18 тестів специфікації зеленими, `mypy --strict` чистий, тести не змінено. Чи можна зливати?

??? question "Подумай: специфікація зелена, типи чисті, тести не змінено. Що ще може бути не так?"
    Усе, про що специфікацію не питали. Тести перевіряють лише ті випадки, які в них записано. Код агента може як завгодно поводитися на даних, яких немає у фікстурі, в іншій операційній системі, на інших версіях бібліотек. Зелений прогін каже «вимоги, які ми записали, виконано», а не «код правильний».

Зелена специфікація — не кінець роботи. Вона перевіряє те, про що її **спитали**. Рецензент шукає інше: що буде з кодом там, де специфікація мовчала. Метод — читати код агента рядок за рядком з питанням **«що буде, якщо…»**, і кожну відповідь, що не влаштовує, записувати тестом.

## Ідея: приймання ремонту { #idea }

Майстри поклали плитку у ванній. Ти перевіряєш: рівно, шви однакові, кольори ті, що в договорі. Усе за договором. Але досвідчений виконроб на цьому не зупиняється. Він виливає відро води на підлогу — чи стече в трап, чи піде під двері? Відкриває гарячу воду на повну — чи не тече з'єднання? Простукує плитку — чи немає пустот? Жодного з цих пунктів у договорі не було. Але саме вони вирішують, чи буде ремонт стояти рік, чи десять.

| Приймання ремонту | Рецензія коду агента |
|---|---|
| пункти договору | тести-специфікація |
| «а якщо вилити відро води?» | «що буде, якщо немає `<category>`?» |
| простукати плитку | прочитати код рядок за рядком |
| запис в акті: «трап не працює» | тест рецензента, що **падає** на коді агента |
| виправлення + повторна перевірка | виправлений код + той самий тест, тепер зелений |

Ідея розділу: **кожна знахідка рецензента стає тестом**. Без тесту виправлення — лише думка; з тестом — вимога, яку наступна зміна не зламає непомітно.

## Три випадки поза специфікацією { #findings }

| Що буде, якщо… | Код агента | Має бути |
|---|---|---|
| у новини немає `<category>` | категорія з URL: `/news/2026/09/26/…` → **«2026»** (для rbc.ua розділ — другий сегмент шляху, для правди — перший) | «Новини» |
| у новини немає `<pubDate>` або він битий | `ValueError` — і **вся стрічка** губиться через одну новину | ця новина без часу, решта — як є |
| Windows без пакета `tzdata` | `ZoneInfoNotFoundError` під час `import news_hub.rss`: у Windows немає системної бази часових поясів | `tzdata` у `requirements.txt` |

Жоден випадок не видно на фікстурі специфікації: у кожної новини там є `<category>` і правильний `pubDate`, а тести йдуть на Linux із системною базою поясів.

??? question "Подумай: у новини немає `<pubDate>`. Що краще — викинути помилку чи зберегти новину без часу? А якщо це одна новина з п'ятдесяти?"
    Для **однієї** новини — зберегти без часу: поле `published_time` у `NewsItem` і так необов'язкове, новина без часу — легальна. А от помилка, що летить з `parse_pravda_rss`, обриває цикл по **всіх** записах — і 49 правильних новин зникають разом з однією неповною. Порівняй з битим XML: там зламано **весь** документ, і `ValueError` — правильна реакція. Межа проста: зламана одна новина — обробляємо її, зламана вся стрічка — кажемо про це вголос.

## Зміна 1: тести рецензента { #review-tests }

Кожна знахідка — тест, який **падає на коді агента**. Без такого тесту виправлення — лише думка рецензента; з ним — вимога, яку наступна зміна (людини чи агента) не зламає непомітно.

```python title="tests/unit/test_pravda_review.py"
ITEM = ('<item><title>Уряд оновив правила вступу до університетів</title>'
        '<link>https://www.pravda.com.ua/news/2026/09/26/7501001/</link>{extra}</item>')


def feed(*items: str) -> str:
    return "<rss><channel>" + "".join(items) + "</channel></rss>"


def test_item_without_category_is_not_named_after_year() -> None:
    """Без <category> категорію брали з URL: /news/2026/09/26/… → «2026»."""
    valid, _ = validate_news(parse_pravda_rss(feed(ITEM.format(extra="<pubDate>Sat, 26 Sep 2026 21:40:00 +0300</pubDate>"))))
    assert [n.category for n in valid] == ["Новини"]


def test_item_without_pub_date_does_not_break_feed() -> None:
    """Одна новина без <pubDate> кидала ValueError — і губилася вся стрічка."""
    news = parse_pravda_rss(feed(ITEM.format(extra="<category>Новини</category>"),
                                 ITEM.replace("7501001", "7501002").format(extra="<pubDate>garbage</pubDate>")))
    assert [n["datetime"] for n in news] == ["", ""]
    valid, rejected = validate_news(news)
    assert (len(valid), rejected, valid[0].published_time) == (2, [], None)


def test_rss_module_imports_without_system_tz_database() -> None:
    """Windows не має системної бази часових поясів: ZoneInfo("Europe/Kyiv") бере її з пакета tzdata.

    Імітуємо: PYTHONTZPATH вказує в порожнечу. Без tzdata в requirements.txt імпорт падав
    (ZoneInfoNotFoundError) — на Windows news_hub.rss не імпортувався б узагалі.
    """
    code = "import news_hub.rss as r; print(r.KYIV)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                            env={"PYTHONTZPATH": "/nonexistent", "PATH": ""}, cwd=".")
    assert result.returncode == 0, result.stderr[-300:]
    assert result.stdout.strip() == "Europe/Kyiv"
```

- **Мінімальна стрічка в самому тесті.** `feed(ITEM…)` — одна-дві новини саме з тим дефектом, який перевіряємо. Велика фікстура тут лише заважала б побачити, про що тест.
- **Два рівні в другому тесті.** Сирі `RawNews` — `datetime == ""`; після моделі — обидві новини валідні, `rejected` порожній, `published_time is None`. Новина без часу — легальна, втрачена стрічка — ні.
- **Інша ОС без іншої ОС.** Третій тест запускає окремий процес Python з `PYTHONTZPATH`, що вказує в порожнечу: так Linux поводиться як Windows без системної бази поясів. Знайти базу можна лише в пакеті `tzdata` — якщо він встановлений.

??? question "Подумай: навіщо третьому тесту окремий процес (`subprocess.run`)? Чому не змінити `PYTHONTZPATH` прямо в тесті через `monkeypatch.setenv`?"
    Бо `zoneinfo` читає `PYTHONTZPATH` один раз — під час імпорту — і запам'ятовує шляхи. До моменту, коли тест почне працювати, `news_hub.rss` уже імпортовано (його імпортують сусідні тести), а `ZoneInfo("Europe/Kyiv")` уже знайдено й закешовано. Змінна середовища, поставлена пізніше, нічого не змінить. Запуск без бази `tzdata`:

    ```python
    import os, zoneinfo
    print("TZPATH до:", zoneinfo.TZPATH[:1])
    os.environ["PYTHONTZPATH"] = "/nonexistent"
    print("TZPATH після setenv:", zoneinfo.TZPATH[:1])
    print(zoneinfo.ZoneInfo("Europe/Kyiv"))
    ```

    ```text
    TZPATH до: ('/usr/share/zoneinfo',)
    TZPATH після setenv: ('/usr/share/zoneinfo',)
    Europe/Kyiv
    ```

    Свіжий процес Python починає з нуля: читає змінну, шукає базу, імпортує модуль — так, як це було б на Windows.

### Результат: на коді агента — 3 failed { #before }

Код агента до рецензії відновлено в копії кроку за діфом [нижче](#fix), `tzdata` у тому оточенні не встановлено:

```text
$ pytest -q -p no:cacheprovider tests/unit/test_pravda.py tests/unit/test_pravda_review.py
…
FAILED tests/unit/test_pravda_review.py::test_item_without_category_is_not_named_after_year
FAILED tests/unit/test_pravda_review.py::test_item_without_pub_date_does_not_break_feed
FAILED tests/unit/test_pravda_review.py::test_rss_module_imports_without_system_tz_database
3 failed, 18 passed in 0.42s
```

Специфікація — 18 passed, як і звітував агент. Тести рецензента — усі три червоні. Третій показує причину в `stderr` дочірнього процесу:

```text
$ PYTHONTZPATH=/nonexistent python -c "import news_hub.rss"
…
  File "/usr/lib/python3.12/zoneinfo/_common.py", line 24, in load_tzdata
    raise ZoneInfoNotFoundError(f"No time zone found with key {key}")
zoneinfo._common.ZoneInfoNotFoundError: 'No time zone found with key Europe/Kyiv'
```

## Зміна 2: виправлення — кілька рядків { #fix }

У коді кроку виправлення позначено коментарем «Рецензія»:

```diff title="news_hub/rss.py і models.py: код агента → після рецензії"
 def _kyiv_datetime(pub_date: str) -> str:
-    parsed = parsedate_to_datetime(pub_date)
+    try:
+        parsed = parsedate_to_datetime(pub_date)
+    except (TypeError, ValueError):
+        return ""                                   # новина без часу, а не втрачена стрічка
+    if parsed.tzinfo is None:
+        parsed = parsed.replace(tzinfo=timezone.utc)  # «-0000» — це UTC, а не час сервера
     return parsed.astimezone(KYIV).replace(tzinfo=None).isoformat()
 ...
-        if len(path) > 1:
-            derived["category"] = CATEGORIES.get(path[1], path[1].capitalize())
+        section = path[1] if is_rbc_host(parts.hostname) and len(path) > 1 else (path[0] if path else "")
+        if section:
+            derived["category"] = CATEGORIES.get(section, section.capitalize())
```

```text title="requirements.txt"
tzdata>=2024.1          # крок 6: ZoneInfo("Europe/Kyiv") у Windows (немає системної бази поясів)
```

??? question "Подумай: навіщо рядок `parsed.replace(tzinfo=timezone.utc)`, якщо жоден тест специфікації його не вимагав?"
    Бо `parsedate_to_datetime` для `-0000` повертає datetime **без поясу**. Якщо такий «наївний» datetime передати в `astimezone`, Python вважатиме його місцевим часом **машини, де запущено код**. На сервері в UTC вийде одне, на ноутбуці в Києві — інше. Код, результат якого залежить від годинника сервера, — тиха помилка, яку не побачиш на своїй машині. Запуск — одразу нижче.

Чому саме так — на справжніх викликах ([`examples/ai_dev_tools/rss_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/rss_demo.py), розділ 4):

```python
from email.utils import parsedate_to_datetime

no_tz = parsedate_to_datetime("Sat, 26 Sep 2026 17:05:00 -0000")
print("-0000 → tzinfo:", no_tz.tzinfo)
for value in ["garbage", ""]:
    try:
        parsedate_to_datetime(value)
    except ValueError as error:
        print(repr(value), "→", type(error).__name__, error)
```

```text
-0000 → tzinfo: None
'garbage' → ValueError Invalid date value or format "garbage"
'' → ValueError Invalid date value or format ""
```

- **Битий і порожній `pubDate` → `ValueError`.** Без `try` один такий запис обриває весь цикл у `parse_pravda_rss` — губляться і правильні новини.
- **`-0000` дає datetime без поясу.** За RFC 2822 це UTC з невідомим місцевим поясом. `astimezone` на такому значенні вважав би його **часом сервера** — і результат залежав би від того, де запущено код. Тому `replace(tzinfo=timezone.utc)` до перетворення.
- **Розділ URL залежить від джерела.** rbc.ua: `/ukr/news/…` — розділ другий; pravda.com.ua: `/news/2026/09/26/…` — перший. Агент узяв правило rbc.ua для всіх доменів.

### Результат: після рецензії { #after }

```text
$ pytest -q -p no:cacheprovider
........................................................................ [ 63%]
.........................................                                [100%]
113 passed in 3.19s
$ mypy --strict news_hub
Success: no issues found in 13 source files
```

92 тести кроку 5 + 18 специфікації + 3 рецензента = 113. Час залежить від машини: в іншому прогоні — `113 passed in 3.10s`.

??? question "Подумай: на Linux системна база поясів є. Що станеться з третім тестом, якщо хтось прибере `tzdata` з оточення «як непотрібну на Linux»?"
    Тест упаде — і на Linux теж, бо він сам вимикає системну базу через `PYTHONTZPATH`. Справжній прогін кроку в оточенні без `tzdata`:

    ```text
    FAILED tests/unit/test_pravda_review.py::test_rss_module_imports_without_system_tz_database
    1 failed, 112 passed in 3.57s
    ```

    Тест стереже не код, а **обіцянку** `requirements.txt`: «з цими пакетами проєкт працює скрізь». Хто прибере `tzdata`, побачить це одразу, а не від користувача Windows.

## Увесь шлях: специфікація → агент → рецензія { #trace }

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1["1 · до агента: специфікація"]
        direction LR
        A1["test_pravda.py<br>18 тестів"] --> A2["pytest: ImportError<br>is_allowed_host ще немає"]
    end
    subgraph S2["2 · агент: 29 кроків"]
        direction LR
        B1["Write rss.py,<br>Edit models.py"] --> B2["hook після кожної правки:<br>pytest -m unit"]
        B2 --> B3["pytest: 104 passed<br>mypy: чисто"]
    end
    subgraph S3["3 · рецензія людини"]
        direction LR
        R1["«що буде, якщо…»:<br>3 нові тести"] --> R2["3 failed<br>на коді агента"]
    end
    subgraph S4["4 · виправлення"]
        direction LR
        F1["rss.py, models.py,<br>requirements.txt"] --> F2["113 passed<br>mypy: чисто"]
    end
    S1 --> S2 --> S3 --> S4

    class A1,B1,R1,F1 step
    class A2,R2 error
    class B2 warning
    class B3 decision
    class F2 success
```

Хто що робить у цьому циклі — у часі:

```mermaid
sequenceDiagram
    participant Л as Людина
    participant A as Claude Code
    participant P as permissions
    participant H as hook
    participant T as тести / mypy

    Л->>Л: специфікація: фікстура + тести, що падають
    Л->>A: задача з критерієм готовності
    loop кожна дія
        A->>P: Edit / Bash / Read
        P-->>A: allow · ask (людині) · deny
        A->>H: правка .py
        H->>T: pytest -m unit
        T-->>A: код 2 + хвіст виводу, якщо впало
    end
    A->>T: pytest, mypy --strict
    A-->>Л: діф + «рішення, які ухвалив сам»
    Л->>Л: рецензія: діф тестів, «що буде, якщо…», інші ОС
    Л->>T: тести рецензента
```

Агент працює всередині циклу «дія → перевірка», але **на вході** (що вважати готовим) і **на виході** (що тести не питали) стоїть людина. Жоден шар не замінює інший: `CLAUDE.md` агент може не виконати, `deny` не знає про логіку, тести не бачать того, про що їх не питали.

## Чекліст рецензії AI-коду { #checklist }

1. **Спершу специфікація** — тести й фікстура до коду. Запусти: вони мають впасти.
2. **Діф тестів окремо.** Чи змінено наявні тести? Чи не закріплює новий тест «тиху» помилку (`== []` на битих даних)?
3. **Дані агента — під підозрою.** Фікстури, яких ти не давав, — вигадані. Чи позначено це?
4. **«Рішення, які ухвалив сам»** — кожне перевір: чи не розширено доступ (домени, ендпоінти, адреси, які завантажує сервер), чи не додано залежність.
5. **«Що буде, якщо…»** — порожнє, відсутнє, битий формат, інший часовий пояс, інша ОС.
6. **Мінімальні версії й інші платформи** — `requirements.txt` мусить казати правду.
7. **Нічого не пропадає мовчки** — кожна відмова видна: `rejected`, `422`, запис у журналі.

## Кейс: AI-проєкт, що «працював» { #case }

Той самий метод на більшому проєкті. AI отримав рольові промпти («You are a Senior Python Architect and Data Scientist…», 12 етапів від EDA до Docker) і згенерував аналітичну платформу: Flask API, Streamlit-дашборд, RandomForest, KMeans, IsolationForest, 57-мегабайтний pickle моделі. Застосунок запускався, усі ендпоінти відповідали `200`, дашборд малював графіки. У промптах жодного разу не попрошено тестів чи критеріїв прийняття; про витік даних сказано одним рядком — і він у коді є.

!!! warning "Чутлива тема"
    Застосунок оцінював ризик депресії студентів і питав про суїцидальні думки. Тут це **кейс рецензії коду**, а не інструмент. Модель на відкритому датасеті не є діагнозом. Цього проєкту немає в репозиторії книги: нижче — знахідки рецензії, а не код для запуску.

Рецензія — тестами на синтетичних даних з колонками справжнього датасету. Кожен тест — одна знахідка; на згенерованому коді падали всі.

### Вада, яку не видно на скриншоті: порядок ключів JSON { #json-order }

Сервіс повертав важливість ознак, відсортовану за спаданням, а дашборд брав перші 12.

??? question "Подумай: сервіс склав словник у правильному порядку — від найважливішої ознаки. Python 3.7+ зберігає порядок ключів словника. Що могло піти не так на шляху до дашборда?"
    Словник по дорозі перетворюється на JSON — і порядок ключів у ньому вирішує вже бібліотека серіалізації, а не Python. `jsonify` у Flask за замовчуванням **сортує ключі за алфавітом**. Запуск — нижче.

Ось той самий словник через `jsonify` ([`examples/ai_dev_tools/json_key_order.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/ai_dev_tools/json_key_order.py)):

```python
from flask import Flask, jsonify

importance = {"Suicidal_enc": 0.27, "Risk_Score": 0.14, "Academic Pressure": 0.11, "Age": 0.03}   # як віддає сервіс
app = Flask("demo")
with app.app_context():
    print("Flask за замовчуванням:", jsonify(importance).get_data(as_text=True).strip())
    app.json.sort_keys = False
    print("sort_keys = False:     ", jsonify(importance).get_data(as_text=True).strip())
```

```text
Flask за замовчуванням: {"Academic Pressure":0.11,"Age":0.03,"Risk_Score":0.14,"Suicidal_enc":0.27}
sort_keys = False:      {"Suicidal_enc":0.27,"Risk_Score":0.14,"Academic Pressure":0.11,"Age":0.03}
```

(Flask 3.1.3.) Графік «Top Feature Importances» показував перші 12 ознак **за абеткою**. Блок «Strongest positive predictors» — `Academic Pressure`, `Age`, `CGPA`. Жодної помилки, жодного попередження, гарний графік. Правильно — `sort_keys = False` у власному JSON-провайдері, а UI сортує сам, не покладаючись на порядок ключів.

Для порівняння, FastAPI той самий словник ключів не переставляє:

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient

app = FastAPI()


@app.get("/importance")
async def importance() -> dict[str, float]:
    return {"Suicidal_enc": 0.27, "Risk_Score": 0.14, "Academic Pressure": 0.11, "Age": 0.03}


print(TestClient(app).get("/importance").text)
```

```text
{"Suicidal_enc":0.27,"Risk_Score":0.14,"Academic Pressure":0.11,"Age":0.03}
```

Але висновок не «FastAPI безпечніший». Порядок ключів JSON-об'єкта — не частина контракту: проміжний сервіс, кеш чи інша бібліотека можуть його змінити. Якщо порядок важливий — віддавай список `[{"name": …, "value": …}]` або сортуй на клієнті.

### Усі знахідки { #case-findings }

| # | Знахідка | Як доведено | Як правильно |
|---|---|---|---|
| 1 | «топ-ознаки» й «найсильніші предиктори» — за абеткою | тест порядку після `jsonify` | `sort_keys=False` у JSON-провайдері, сортування в UI |
| 2 | назви кластерів вшиті в UI: «Sleep Deprived» — кластер, що спить **найбільше** (8,15 год), «Financially Stressed» — кластер з 2 людей | центроїди згенерованої моделі; тест «назва відповідає профілю» | назву дає профіль кластера порівняно з середнім |
| 3 | `/api/predict` приймав похідні ознаки від клієнта: `Risk_Score=-100` змінював прогноз; `Age=-500` → `200`; пропущене поле → `500` з текстом pandas | тести з поганими даними | Pydantic-модель профілю з `extra="forbid"` → `422`; похідні ознаки рахує сервер, одна функція для навчання й прогнозу |
| 4 | повзунок CGPA ні на що не впливав: CGPA немає в ознаках моделі | прогноз з CGPA 0,1 і 10 однаковий | повзунок прибрано; невідоме поле → `422` |
| 5 | `POST /api/train` без захисту перезаписував модель | тест: без токена → `403` | заголовок `X-Admin-Token` проти `ADMIN_TOKEN` через `hmac.compare_digest`; без змінної — ендпоінт вимкнено |
| 6 | витік даних: імпутер і скейлер навчались на всіх рядках до `train_test_split` | тест: медіани імпутера = медіани навчальної вибірки | `Pipeline`, навчений лише на навчальній частині; скейлер для лісу прибрано |
| 7 | pickle на 57 МБ читався з диска на кожен запит; перезапис на місці | тест: 3 прогнози — 0 читань з диска | кеш у пам'яті, атомарна заміна файлу, версія scikit-learn у файлі |
| 8 | `/api/groups` дописував колонку в кешований DataFrame | тест: після `/api/groups` у `/api/summary` є чужа колонка | `.copy()` |
| 9 | невідоме значення у стовпці → `NaN` у відповіді — невалідний JSON | тест зі строгим парсером JSON | `null`, `allow_nan=False` |
| 10 | папка `ui/pages/` — Streamlit автоматично додає 5 порожніх сторінок у меню | Streamlit AppTest | `ui/views/` |

А ще: пороги ризику в UI (0,3 / 0,5) не збігались з бекендом (0,5 / 0,75); `delta="vs overall"` — підпис без порівняння; `requirements.txt` з `==` під Python 3.11, без колес для 3.13.

Майже жодна з десяти вад не видає себе помилкою: виняток — `500` через пропущене поле. Решта дає **правдоподібну неправду**: відсортований не за тим графік, упевнену назву кластера, прогноз, що реагує на підроблене поле. Це головний ризик AI-коду — і саме тому рецензія пише тести, а не дивиться на скриншот.

Знахідки 3 і 5 — це теми книги: перевірка вхідних даних моделлю з `422` ([крок 1](../01_fastapi_basics/index.md)) і захист ендпоінтів, що змінюють стан ([крок 8](../08_security/index.md)).

## Правило { #rule }

!!! tip "Правило"
    Зелена специфікація — початок рецензії, а не кінець. Читай код агента з питанням «що буде, якщо…» (порожнє, відсутнє, битий формат, інший пояс, інша ОС) і кожну знахідку записуй тестом, який **падає на коді агента** і проходить після виправлення. Головний ризик AI-коду — не падіння, а правдоподібна неправда.

## Підсумок { #summary }

1. **Зелена специфікація — початок рецензії.** Вона перевіряє лише те, про що спитали.
2. **«Що буде, якщо…»** — порожнє, відсутнє, битий формат, інший пояс, інша ОС. Три такі питання знайшли три вади в коді, що пройшов 18 тестів.
3. **Знахідка = тест, що падає на коді агента.** `3 failed` до виправлення, `113 passed` після; тест рецензента стереже й `requirements.txt`.
4. **Одна зламана новина ≠ зламана стрічка.** Неповний запис обробляємо, битий документ — `ValueError`.
5. **Головний ризик AI-коду — правдоподібна неправда.** Графік за абеткою, упевнена назва кластера, прогноз на підробленому полі — без жодної помилки.

## Перевір себе { #self-check }

1. Навіщо оформлювати знахідку рецензента тестом, а не просто виправити код?
2. Чому тест `test_rss_module_imports_without_system_tz_database` запускає окремий процес?
3. `parsedate_to_datetime("… -0000")` повертає datetime без поясу. Чим це небезпечно для `astimezone`?
4. Чому категорія новини «Української правди» без `<category>` ставала «2026»?
5. Flask сортує ключі JSON, FastAPI — ні. Чи означає це, що на FastAPI можна покладатися на порядок ключів?

??? success "Відповіді"

    1. Без тесту виправлення — лише думка рецензента: наступна зміна (людини чи агента) може тихо повернути ваду. Тест, що падав на коді агента й проходить після виправлення, робить знахідку вимогою.
    2. `zoneinfo` читає `PYTHONTZPATH` один раз — під час імпорту, а `ZoneInfo` кешує знайдені пояси. У процесі pytest це вже сталося. Свіжий процес починає з нуля й поводиться як Windows без системної бази.
    3. `astimezone` вважає наївний datetime місцевим часом машини — результат залежить від того, де запущено код. Тому спершу `replace(tzinfo=timezone.utc)`: `-0000` за RFC 2822 — це UTC.
    4. Агент узяв правило rbc.ua (`/ukr/news/…` — розділ другий сегмент шляху) для всіх доменів. У «Української правди» шлях `/news/2026/09/26/…`, тож другим сегментом виявився рік.
    5. Ні. Порядок ключів JSON-об'єкта — не частина контракту: проміжний сервіс, кеш чи інша бібліотека можуть його змінити. Якщо порядок важливий — віддавай список або сортуй на клієнті.

**Далі:** [Контрольна точка](checkpoint.md) — перевірка кроку, практика, самоперевірка.

**Офіційна документація:** [Claude Code: Best practices](https://code.claude.com/docs/en/best-practices) — як ставити задачу; [pytest: Get Started](https://docs.pytest.org/en/stable/getting-started.html) — перший тест.
