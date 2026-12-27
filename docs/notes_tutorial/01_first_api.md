---
title: "Перший API на FastAPI: встановлення, запуск і Hello World"
description: "Як створити перший API на FastAPI: один файл, команда fastapi dev, відповідь JSON у браузері й через curl, документація /docs і журнал сервера."
---

# Перший API на FastAPI: встановлення, запуск і Hello World { #first-api }

**Коротко.** Перший API на FastAPI – це один файл: створи `app = FastAPI()`, додай функцію з декоратором `@app.get("/")` і запусти сервер командою `fastapi dev`. Відповідь JSON побачиш у браузері, а документація вже чекає за адресою `/docs`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 1 з 24 · [2. GET: один запис, 404 і пошук →](02_reading.md)
> Код: [`api_01_hello`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_01_hello), [`api_02_more_endpoints`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_02_more_endpoints).
> Теорія: [Що таке FastAPI і навіщо він потрібен: простий приклад](../03_fastapi_core/what_is_fastapi.md), [Анатомія HTTP](../01_http_and_rest/http_anatomy.md).

> **Що ти винесеш з цього розділу.** Ти запустиш перший сервер на FastAPI, отримаєш від нього JSON у браузері й через `curl`, відкриєш документацію `/docs`, яку ніхто не писав руками, і навчишся читати консоль сервера: що прийшло, яку функцію викликали, що пішло назад. Потім додаси ще дві адреси й список нотаток.

## Де ми зараз { #where-we-are }

Нічого ще немає. Є Дмитро, який знає Django, і Тарас, якому потрібен JSON для мобільного застосунку ([історія маршруту](index.md#story)). Сьогодні Дмитро робить найменший можливий API: одна адреса, одна відповідь.

## Історія: найкоротша розмова з сервером { #story }

Тарас не хоче чекати, поки Дмитро зробить усе. «Дай мені хоч щось, — просить він, — одну адресу, яка відповідає. Я перевірю, що мій застосунок взагалі вміє говорити з твоїм сервером».

У Django Дмитро зробив би для цього проєкт (`startproject`), застосунок (`startapp`), функцію у `views.py`, рядок в `urls.py`, і ще `settings.py`. П'ять файлів, щоб сказати «Привіт».

??? question "Подумай: що мінімально потрібно серверу, щоб відповісти на запит `GET /`?"
    Лише дві речі:

    1. **Зв'язок «адреса → функція»**: коли прийде `GET` на `/`, викликати ось цю функцію.
    2. **Сама функція**, яка повертає дані.

    Усе інше — налаштування, база, шаблони, адмінка — для «Привіт» не потрібне. У Django ці дві речі теж є: `path("", views.hello)` в `urls.py` і `def hello(request)` у `views.py`. Просто навколо них — каркас цілого сайту. FastAPI дає лише ці дві речі — і нічого зайвого.

## Ідея: вивіска над дверима { #idea }

Уяви коридор з дверима. Над кожними — вивіска: «`GET /` — привітання», «`GET /notes` — список нотаток». Відвідувач (клієнт) читає вивіску й стукає в потрібні двері. За дверима сидить працівник (твоя функція), який відповідає.

| У коридорі | У FastAPI |
|---|---|
| вивіска над дверима | декоратор `@app.get("/")` |
| працівник за дверима | функція `def hello()` |
| коридор з усіма дверима | застосунок `app = FastAPI()` |
| черговий на вході, який веде до потрібних дверей | FastAPI: шукає функцію за методом і адресою |
| двері, яких нема | відповідь `404 Not Found` — черговий каже «такого тут нема» |

## Крок 1. Перший ендпоінт { #step-1 }

Весь сервер — файл [`api_01_hello/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/main.py) (без коментарів):

```python title="api_01_hello/main.py"
from fastapi import FastAPI

from request_log import log_requests, log_step

app = FastAPI()
log_requests(app)                    # друкує кожен запит у консоль сервера


@app.get("/")
def hello():
    """Привітання. Docstring функції FastAPI показує в /docs як опис ендпоінта."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}
```

Рядок за рядком:

| Код | Що означає |
|---|---|
| `app = FastAPI()` | **застосунок** — той самий «коридор». Саме його запускає сервер |
| `@app.get("/")` | **декоратор**: «коли прийде `GET` на адресу `/`, виклич функцію нижче» |
| `def hello():` | звичайна функція Python. У FastAPI її називають **ендпоінтом** (endpoint) або **операцією шляху** (path operation) |
| `return {"message": ...}` | звичайний словник; FastAPI сам перетворить його на **JSON** |
| `log_requests(app)`, `log_step(...)` | допоміжні рядки з [`request_log.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/request_log.py): друкують у консоль, що відбувається. FastAPI їх не потребує, це для тебе |

Три слова, які трапляться в кожному розділі:

- **Декоратор** — рядок з `@` над функцією. `@app.get("/")` **не викликає** функцію зараз. Він лише **реєструє** її: «на `GET /` відповідай цією функцією». Викличе її FastAPI потім, коли прийде запит.
- **Метод HTTP** — дієслово запиту: `GET` (прочитати), `POST` (створити), `PATCH` (змінити), `DELETE` (видалити). Декоратор називається так само: `@app.get`, `@app.post`, `@app.patch`, `@app.delete`.
- **JSON** — текстовий формат даних, який розуміють усі мови програмування. Словник Python `{"done": False}` у JSON — це `{"done": false}`. Тарасів застосунок на телефоні прочитає саме JSON.

??? question "Подумай: чому у функції `hello` немає параметра `request`, як у Django-view `def hello(request)`?"
    У Django view **завжди** отримує об'єкт `request` і сам дістає з нього все потрібне: `request.GET`, `request.POST`.

    У FastAPI функція отримує **лише те, що оголосила** в параметрах. `hello` нічого не просить — нічого й не отримує. У наступному розділі ти побачиш `def get_note(note_id: int)`: FastAPI сам дістане `note_id` з адреси, перетворить на число й передасть. Це головна ідея FastAPI: **ти описуєш, що потрібно функції, а FastAPI це добуває**.

### Запуск { #run }

З папки `examples/notes_api/api_01_hello`:

=== "Linux / macOS"

    ```bash
    python3 -m venv .venv
    source .venv/bin/activate
    pip install -r requirements.txt
    fastapi dev
    ```

=== "Windows (PowerShell)"

    ```powershell
    py -m venv .venv
    .venv\Scripts\Activate.ps1
    pip install -r requirements.txt
    fastapi dev
    ```

Потрібен Python 3.11 або новіший: на старішому `pip` не знайде свіжого FastAPI (`Requires-Python >=3.11`). Різниця між системами — лише в перших двох командах; далі все однаково. WSL, «running scripts is disabled», зайнятий порт та інші пастки: [Запуск прикладів на Windows, Linux, macOS](https://github.com/NikoriakViktor/news_hub/blob/main/examples/RUNNING.md).

- `python3 -m venv .venv` (Windows: `py -m venv .venv`) — **віртуальне середовище**: окрема папка з власним Python і бібліотеками, щоб бібліотеки цього проєкту не змішувались з іншими.
- `pip install -r requirements.txt` — встановити `fastapi[standard]`: сам FastAPI, команду `fastapi` і сервер **uvicorn**, який слухає мережу й передає запити застосунку.
- `fastapi dev` — запустити сервер у режимі розробки: змінив файл — сервер перезапустився сам. Яку змінну запускати, команда бере з [`pyproject.toml`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_01_hello/pyproject.toml): `entrypoint = "main:app"` — «файл `main.py`, змінна `app`».

Документація FastAPI радить робити те саме інструментом `uv`: тоді середовище створюється саме, а вмикати його не треба. Поки що вистачить `pip`, а `uv` з'явиться у [розділі 7+](07b_uv_project.md), коли проєкт запускатиме ще й Тарас.

Термінал «завис» — це нормально: сервер працює й чекає запитів. Зупинити — `Ctrl+C`. Адреса `http://127.0.0.1:8000`: `127.0.0.1` — твій комп'ютер, `8000` — порт, номер «дверей», за якими слухає сервер.

### Результат { #result-1 }

Браузер — теж клієнт: відкрий http://127.0.0.1:8000/. Або в другому терміналі — `curl`, програма, яка надсилає HTTP-запит і друкує відповідь. Вивід (у квадратних дужках — код відповіді):

```text
$ curl http://127.0.0.1:8000/
{"message":"Привіт, FastAPI!"}
[HTTP 200]
$ curl http://127.0.0.1:8000/nothing
{"detail":"Not Found"}
[HTTP 404]
```

А ось що в цей час надрукував **сервер** (справжня консоль):

```text
──► GET /
    ендпоінт hello
◄── 200 GET / · 9.5 мс

──► GET /nothing
◄── 404 GET /nothing · 0.3 мс   ← FastAPI відповів сам, наш код не викликався
```

Як читати ці рядки — головна навичка всього маршруту:

| Рядок | Що означає |
|---|---|
| `──► GET /` | запит прийшов на сервер: метод і адреса |
| `    ендпоінт hello` | FastAPI викликав **нашу** функцію `hello` |
| `◄── 200 GET / · 9.5 мс` | що сервер відповів і скільки це тривало |
| немає рядків між `──►` і `◄──` | наш код **не** викликався: FastAPI відповів сам |

На `/nothing` вивіски немає — черговий-FastAPI сам відповів `404`, і жоден рядок нашого коду не виконався. Помилку «не знайдено» ми не писали.

### Документація, яку ніхто не писав { #docs }

Відкрий http://127.0.0.1:8000/docs. Це **Swagger UI** — сторінка, де видно всі ендпоінти, і кожен можна викликати кнопкою **Try it out → Execute**. Опис ендпоінта — це docstring функції `hello`.

Звідки вона знає про наші ендпоінти? FastAPI будує опис API у форматі **OpenAPI** і віддає його за адресою `/openapi.json`. Справжній фрагмент:

```text
openapi keys: ['openapi', 'info', 'paths']
paths: {"/": {"get": {"summary": "Hello", "description": "Привітання. Docstring функції FastAPI показує в /docs як опис ендпоінта.", "operationId": "hello__get", ...}}}
```

`/docs` лише малює цей JSON. Назва функції `hello` стала `summary`, docstring — `description`. Тарас може відкрити `/docs` і сам побачити, що вміє сервер Дмитра, — без жодного листа з поясненнями.

??? question "Подумай: Дмитро перейменував функцію `hello` на `greet`. Що зміниться в `/docs`? А в адресі?"
    У `/docs` зміниться назва (`summary`: «Greet»). Адреса — **ні**: вона записана в декораторі `@app.get("/")`, а не в назві функції. Клієнт бачить адресу й метод; назва функції — внутрішня справа сервера.

## Крок 2. Кілька адрес і перші дані { #step-2 }

Тарас задоволений: його застосунок отримав `{"message": ...}`. «Тепер дай мені нотатки, — каже він. — І щось про сам сервер: як називається, скільки нотаток».

Нотаток поки немає де зберігати — бази ще нема. Дмитро бере найпростіше сховище, яке є в Python: **словник у пам'яті**. Ключ — номер нотатки, значення — сама нотатка. [`api_02_more_endpoints/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_02_more_endpoints/main.py):

```python title="api_02_more_endpoints/main.py"
app = FastAPI(title="Нотатки")       # title видно вгорі сторінки /docs

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


@app.get("/")
def hello():
    """Привітання."""
    log_step("ендпоінт hello")
    return {"message": "Привіт, FastAPI!"}


@app.get("/about")
def about():
    """Що це за застосунок."""
    log_step("ендпоінт about")
    return {"app": "Нотатки", "version": 2, "notes_count": len(NOTES)}


@app.get("/notes")
def list_notes():
    """Усі нотатки списком."""
    log_step("ендпоінт list_notes")
    return list(NOTES.values())          # dict.values() → список словників → JSON-масив
```

Що нового:

- **Кілька ендпоінтів в одному застосунку.** Кожна адреса — свій декоратор і своя функція. Коридор, у якому троє дверей.
- **`FastAPI(title="Нотатки")`** — назва вгорі `/docs`.
- **Функція може повернути список.** `list(NOTES.values())` — список словників; у JSON це **масив** `[...]`.

### Результат { #result-2 }

```text
$ curl http://127.0.0.1:8000/about
{"app":"Нотатки","version":2,"notes_count":3}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false},{"id":3,"title":"Подзвонити мамі","done":true}]
[HTTP 200]
$ curl http://127.0.0.1:8000/nothing
{"detail":"Not Found"}
[HTTP 404]
```

Python-значення `False` у відповіді стало JSON-значенням `false`: FastAPI перетворив словник на JSON сам.

??? question "Подумай: Тарас додав нотатку прямо в словник `NOTES` і перезапустив сервер. Що він побачить у `/notes`?"
    Знову три нотатки. Словник живе в **пам'яті процесу** сервера. Процес зупинився — пам'ять звільнилась; запустився — словник знову створився з тих трьох рядків у коді. `fastapi dev` до того ж перезапускає сервер після кожного збереження файлу.

    Поки що це навіть зручно: кожен запуск починається з чистих даних. Але справжньому застосунку потрібна пам'ять, яка переживає перезапуск. Цю проблему Дмитро розв'яже в [розділі 8](08_raw_sql.md) — базою даних.

### Як FastAPI обирає функцію { #routing }

```mermaid
flowchart TD
    subgraph s1["1. Запит прийшов"]
        direction LR
        req["GET /about"]
    end
    subgraph s2["2. FastAPI шукає вивіску"]
        direction LR
        find{"є функція для<br>GET /about?"}
    end
    subgraph s3["3. Відповідь"]
        direction LR
        invokeAbout["викликати about()<br>словник → JSON, 200"]
        nf["404 Not Found<br>наш код не викликався"]
    end
    req --> find
    find -->|так| invokeAbout
    find -->|ні| nf
    class req step;
    class find decision;
    class invokeAbout success;
    class nf error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

FastAPI шукає функцію за **парою «метод + адреса»**. `GET /notes` і `POST /notes` — це дві різні вивіски над тими самими дверима. До `POST` дійде [розділ 3](03_writing.md).

## Правило { #rule }

- Ендпоінт = **декоратор** (метод + адреса) + **функція**. Декоратор реєструє, FastAPI викликає.
- Функція повертає звичайні дані Python (словник, список) — FastAPI перетворює їх на JSON.
- Адреси без функції FastAPI обробляє сам: `404`. У консолі це видно — між `──►` і `◄──` порожньо.
- `/docs` і `/openapi.json` з'являються самі: з адрес, назв функцій і docstring.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| «адреса → функція» | рядок `path("about/", views.about)` в `urls.py` | декоратор `@app.get("/about")` над функцією |
| функція | `def about(request): ...` у `views.py` | `def about(): ...` — без `request` |
| повернути JSON | `return JsonResponse({...})` | `return {...}` |
| повернути список | `JsonResponse([...], safe=False)` | `return [...]` |
| немає адреси | `404` від Django | `404` від FastAPI |
| документація API | немає (у DRF — окрема бібліотека) | `/docs` і `/openapi.json` самі |
| запуск для розробки | `python manage.py runserver` | `fastapi dev` |
| мінімум файлів | `manage.py`, `settings.py`, `urls.py`, `views.py`, … | `main.py` |

Як те саме влаштовано в Django — [URL і view](https://nikoriak.dev/notes_chat_app/tutorials/01_hello_django/urls_and_views/) у книзі Notes Chat App.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index examples/notes_api/api_01_hello/main.py examples/notes_api/api_02_more_endpoints/main.py
```

`1 file changed, 34 insertions(+), 18 deletions(-)`. Головне в різниці (коментарі пропущено):

```diff
-app = FastAPI()
+app = FastAPI(title="Нотатки")       # title видно вгорі сторінки /docs
+NOTES = {
+    1: {"id": 1, "title": "Купити молоко", "done": False},
+    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
+    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
+}
+@app.get("/about")
+def about():
+    ...
+@app.get("/notes")
+def list_notes():
+    ...
+    return list(NOTES.values())
```

## Перевір себе { #check }

??? question "1. Що робить рядок `@app.get("/notes")` у момент, коли Python читає файл?"
    Лише реєструє функцію під нею як відповідь на `GET /notes`. Сама функція викличеться пізніше — на кожен такий запит.

??? question "2. У консолі сервера між `──► GET /favicon.ico` і `◄── 404` немає жодного рядка. Що це означає?"
    Браузер сам попросив іконку сайту, а такої адреси в застосунку немає. FastAPI відповів `404` сам, наш код не викликався.

??? question "3. Функція повернула `{"done": False}`. Що отримає клієнт?"
    Текст JSON `{"done":false}` з кодом `200`. Перетворення Python → JSON робить FastAPI.

??? question "4. Де в `/docs` береться опис ендпоінта?"
    З docstring функції. Назва функції стає заголовком (`summary`).

??? question "5. Чому нотатки, додані в словник під час роботи, зникають після перезапуску?"
    Словник живе в пам'яті процесу сервера. Новий процес — новий словник з коду.

## Що далі { #next }

**Точка росту.** Тарас отримав увесь список. Але на екрані однієї нотатки йому потрібна **одна** нотатка — за номером. І пошук. [Розділ 2. Читаємо: шлях і рядок запиту](02_reading.md).

Офіційна документація FastAPI (українською): [Перші кроки](https://fastapi.tiangolo.com/uk/tutorial/first-steps/) — [операція шляху і декоратор](https://fastapi.tiangolo.com/uk/tutorial/first-steps/#step-3-create-a-path-operation), [інтерактивна документація `/docs`](https://fastapi.tiangolo.com/uk/tutorial/first-steps/#interactive-api-docs).
