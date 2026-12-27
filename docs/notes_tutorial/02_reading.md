---
title: "FastAPI GET за id: як повернути запис, 404 і пошук"
description: "GET-запит у FastAPI: один запис за id з адреси, відповідь 404 через HTTPException, пошук і фільтр через параметри запиту та перевірка типів з кодом 422."
---

# FastAPI GET за id: як повернути запис, 404 і пошук { #reading }

**Коротко.** Щоб віддати один запис, постав його номер в адресу: `/notes/{note_id}` і параметр функції `note_id: int`. Якщо запису немає, зроби `raise HTTPException(status_code=404)`. Пошук і фільтри передавай після знака питання: `/notes?search=мол&done=true`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 2 з 24 · [← 1. Перший API: запуск](01_first_api.md) · [3. POST: створюємо запис →](03_writing.md)
> Код: [`api_03_path_params`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_03_path_params), [`api_04_not_found`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_04_not_found), [`api_05_query_params`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_05_query_params).
> Теорія: [Параметри шляху і рядка запиту](../03_fastapi_core/path_and_query.md), [Коди відповідей HTTP: список, значення і коли який](../01_http_and_rest/status_codes.md), [Помилка — це `raise`](../03_fastapi_core/responses_and_errors.md#http-exception).

> **Що ти винесеш з цього розділу.** Ти навчишся брати дані з адреси запиту двома способами: зі **шляху** (`/notes/2`) і з **рядка запиту** (`/notes?search=мол&done=true`). Побачиш, як анотація типу `note_id: int` сама перевіряє вхід і дає `422`, як правильно відповісти `404`, і як FastAPI вирішує, звідки взяти кожен параметр функції.

## Де ми зараз { #where-we-are }

Після [розділу 1](01_first_api.md) сервер Дмитра має `GET /`, `GET /about` і `GET /notes` — увесь список. Нотатки лежать у словнику `NOTES`.

## Історія: екран однієї нотатки { #story }

Тарас малює в застосунку два екрани. На першому — список. Натиснув на нотатку — відкрився другий екран: лише вона.

«Мені щоразу завантажувати весь список, щоб показати одну нотатку? — питає він. — А якщо їх тисяча?»

??? question "Подумай: як клієнт може сказати серверу «дай нотатку номер 2»? Де в HTTP-запиті місце для цього числа?"
    У запиту `GET` тіла зазвичай немає — є лише **адреса** (і заголовки). Отже, число має бути в адресі. Є два звичні способи:

    - у **шляху**: `/notes/2` — «ресурс нотатка номер 2»;
    - у **рядку запиту** після `?`: `/notes?id=2`.

    Для «конкретний ресурс за номером» прийнято перший спосіб: адреса `/notes/2` сама по собі означає одну нотатку. Другий спосіб — для налаштувань: пошук, фільтр, кількість. Цей розділ — про обидва.

## Ідея: адреса квартири і побажання кур'єру { #idea }

Адреса доставки: «вулиця Нотаток, будинок **2**» — це **шлях**, без нього посилку не доставити. А «подзвоніть за годину, залиште біля дверей» — **побажання**: їх може не бути, вони не змінюють, куди саме везти.

| Доставка | HTTP | FastAPI |
|---|---|---|
| номер будинку — обов'язковий, частина адреси | шлях `/notes/2` | параметр шляху `{note_id}` |
| побажання — необов'язкові, «ім'я=значення» | рядок запиту `?search=мол&limit=5` | параметр функції, якого немає в шляху |
| будинку з таким номером нема | `404 Not Found` | `raise HTTPException(404)` |
| номер будинку — «абв» | `422` — неправильний запит | FastAPI перевіряє тип сам |

## Крок 3. Параметр шляху { #path }

[`api_03_path_params/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_03_path_params/main.py):

```python title="api_03_path_params/main.py"
# {note_id} у адресі і параметр note_id у функції мають однакову назву — так FastAPI їх зв'язує.
@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """Одна нотатка за її id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return NOTES.get(note_id)            # немає такого id → None → у JSON це null
```

Два нові записи:

- **`{note_id}` у шляху** — змінна частина адреси. Під цю вивіску підходять `/notes/1`, `/notes/2`, `/notes/abc` — будь-що після `/notes/`.
- **`note_id: int` у функції** — FastAPI бачить, що в шляху є `{note_id}`, а у функції є параметр з **тією самою назвою**, і з'єднує їх. Анотація `int` каже: «мені потрібне ціле число».

З адреси завжди приходить **текст**: `"2"`. Анотація `: int` змушує FastAPI (точніше, бібліотеку Pydantic під ним) перетворити текст на число до виклику функції. Не вийшло — функцію не викликають зовсім.

### Результат { #result-3 }

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
$ curl http://127.0.0.1:8000/notes/99
null
[HTTP 200]
```

Консоль сервера:

```text
──► GET /notes/2
    ендпоінт get_note(note_id=2)
◄── 200 GET /notes/2 · 7.9 мс

──► GET /notes/abc
◄── 422 GET /notes/abc · 0.6 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes/99
    ендпоінт get_note(note_id=99)
◄── 200 GET /notes/99 · 0.8 мс
```

Три запити — три різні історії:

1. `/notes/2` — `"2"` стало числом `2` (у консолі `note_id=2` без лапок), функція знайшла нотатку.
2. `/notes/abc` — `"abc"` не число. FastAPI відповів **`422 Unprocessable Entity`** сам, `get_note` не викликалась. Перевірку ми не писали — її написала анотація `: int`.
3. `/notes/99` — число правильне, функція викликалась, але `NOTES.get(99)` повернув `None`, а в JSON це `null`. І статус **`200 OK`**.

### Як читати помилку `422` { #read-422 }

| Поле | Значення | Що означає |
|---|---|---|
| `type` | `int_parsing` | вид помилки: не вдалося прочитати ціле число |
| `loc` | `["path", "note_id"]` | **де**: у шляху, параметр `note_id` |
| `msg` | `Input should be a valid integer...` | пояснення для людини |
| `input` | `"abc"` | що саме прийшло |

`loc` — найкорисніше поле: перше слово каже, **звідки** FastAPI брав значення (`path`, `query`, `body`). Ти ще не раз його побачиш.

??? question "Подумай: що не так з відповіддю `null` і статусом `200` на `/notes/99`?"
    Статус `200` означає «усе добре, ось дані». Тарасів застосунок отримає `200`, спробує показати нотатку — і впаде на `null.title`. Клієнт мусить окремо перевіряти «а раптом `null`».

    HTTP має для цього окремий код: **`404 Not Found`** — «такого ресурсу немає». Тоді застосунок перевіряє лише статус: `200` — малюю нотатку, `404` — пишу «нотатку видалено».

## Крок 4. `404`: «такої нотатки немає» { #not-found }

[`api_04_not_found/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_04_not_found/main.py):

```python title="api_04_not_found/main.py"
from fastapi import FastAPI, HTTPException


@app.get("/notes/{note_id}")
def get_note(note_id: int):
    """Одна нотатка за її id. Немає такої — 404."""
    log_step("ендпоінт get_note", note_id=note_id)
    if note_id not in NOTES:
        # raise, а не return: функція далі не виконується, клієнт отримує статус 404
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

**`HTTPException`** — виняток, який FastAPI вміє перетворювати на HTTP-відповідь: `status_code` стане статусом, `detail` — тілом `{"detail": ...}`.

Чому **`raise`**, а не `return`? `return` повертає **дані** зі статусом успіху. `raise` **перериває** функцію: рядок `return NOTES[note_id]` уже не виконається. Пізніше, коли перевірку «чи є нотатка» винесуть в окрему функцію ([розділ 4](04_crud.md)), `raise` з неї перерве **і** ендпоінт, який її викликав. `return` так не вміє.

### Результат { #result-4 }

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl http://127.0.0.1:8000/notes/99
{"detail":"Нотатку 99 не знайдено"}
[HTTP 404]
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
```

```text
──► GET /notes/99
    ендпоінт get_note(note_id=99)
◄── 404 GET /notes/99 · 1.0 мс

──► GET /notes/abc
◄── 422 GET /notes/abc · 0.4 мс   ← FastAPI відповів сам, наш код не викликався
```

Порівняй два рядки: на `99` наш код **викликався** і сам вирішив, що нотатки нема. На `abc` — не викликався зовсім. `404` — рішення твого коду, `422` — рішення FastAPI.

| Код | Хто вирішує | Коли |
|---|---|---|
| `200 OK` | твій код (`return`) | усе добре |
| `404 Not Found` | FastAPI (немає адреси) або твій код (`raise HTTPException(404)`) | такого ресурсу немає |
| `422 Unprocessable Entity` | FastAPI | запит не пройшов перевірку типів |

## Крок 5. Параметри рядка запиту { #query }

Тарас додає на екран списку поле пошуку і перемикач «лише виконані». А ще хоче отримувати нотатки порціями, не всі одразу.

??? question "Подумай: пошук, фільтр і кількість — обов'язкові? Чи можна їх записати в шлях, як `note_id`?"
    Ні, усі три **необов'язкові**: без пошуку — усі нотатки, без фільтра — і виконані, і ні. Шлях же — це адреса ресурсу, у ньому кожна частина обов'язкова: `/notes/мол/true/5` читається погано, і не можна пропустити середню частину.

    Для необов'язкових налаштувань є **рядок запиту**: `/notes?search=мол&done=true&limit=5`. Пари «ім'я=значення», будь-яка може бути відсутня, порядок не важливий.

[`api_05_query_params/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_05_query_params/main.py):

```python title="api_05_query_params/main.py"
@app.get("/notes")
def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
    """Нотатки з пошуком за текстом, фільтром «виконано» і обмеженням кількості."""
    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
    result = list(NOTES.values())
    if search:                                            # порожній рядок → не шукаємо
        result = [n for n in result if search.lower() in n["title"].lower()]
    if done is not None:                                  # None → фільтр не задано
        result = [n for n in result if n["done"] == done]
    return result[:limit]
```

Жодного нового імпорту — лише параметри функції. Правило FastAPI просте: **параметр простого типу, якого немає в шляху, береться з рядка запиту.** У шляху `/notes` немає `{search}`, отже `search` — з `?search=...`.

| Параметр | Значення за замовчуванням | Що означає |
|---|---|---|
| `search: str = ""` | порожній рядок | не передали — не шукаємо |
| `done: bool \| None = None` | `None` | **три** стани: `True`, `False` або «фільтр не задано» |
| `limit: int = 10` | `10` | не передали — 10 нотаток |

Значення за замовчуванням робить параметр **необов'язковим**. Без нього (`search: str`) FastAPI вимагав би `?search=` у кожному запиті, інакше — `422`.

Чому `done: bool | None`, а не `done: bool = False`? Бо «покажи невиконані» (`done=false`) і «мені байдуже» (параметра немає) — різні побажання. З `bool = False` їх не розрізнити.

### Як побудувати рядок запиту { #query-string }

```text
/notes ? search=молоко & done=false & limit=2
       │ └ ім'я=значення └ & — наступна пара
       └ ? — початок рядка запиту, один раз
```

- `?` — один раз, відділяє шлях від параметрів.
- `&` — між парами.
- Кирилиця й пробіли в адресі **кодуються**: `молоко` → `%D0%BC%D0%BE...`. Браузер і бібліотеки клієнтів (`curl --data-urlencode`, `requests`) роблять це самі.

### Результат { #result-5 }

```text
$ curl http://127.0.0.1:8000/notes?limit=2
[{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
[HTTP 200]
$ curl -G http://127.0.0.1:8000/notes --data-urlencode search=молоко
[{"id":1,"title":"Купити молоко","done":false}]
[HTTP 200]
$ curl "http://127.0.0.1:8000/notes?done=true"
[{"id":3,"title":"Подзвонити мамі","done":true}]
[HTTP 200]
$ curl -G http://127.0.0.1:8000/notes --data-urlencode search=Купити --data-urlencode done=false --data-urlencode limit=1
[{"id":1,"title":"Купити молоко","done":false}]
[HTTP 200]
$ curl "http://127.0.0.1:8000/notes?limit=abc"
{"detail":[{"type":"int_parsing","loc":["query","limit"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
[HTTP 422]
```

Консоль сервера показує, що саме отримала функція — уже **перетворені** значення:

```text
──► GET /notes
    ендпоінт list_notes(search='', done=None, limit=10)
◄── 200 GET /notes · 3.9 мс

──► GET /notes?done=true
    ендпоінт list_notes(search='', done=True, limit=10)
◄── 200 GET /notes?done=true · 0.6 мс

──► GET /notes?search=Купити&done=false&limit=1
    ендпоінт list_notes(search='Купити', done=False, limit=1)
◄── 200 GET /notes?search=Купити&done=false&limit=1 · 0.7 мс

──► GET /notes?limit=abc
◄── 422 GET /notes?limit=abc · 0.5 мс   ← FastAPI відповів сам, наш код не викликався
```

- Без параметрів функція отримала значення за замовчуванням: `search=''`, `done=None`, `limit=10`.
- Текст `"true"` з адреси став Python-значенням `True`.
- У помилці `loc: ["query", "limit"]` — **з рядка запиту**, параметр `limit`. Порівняй з `["path", "note_id"]` у кроці 3.

### Що Pydantic вважає «так» і «ні» { #bool }

Відповіді на різні значення `done` (через `TestClient`):

```text
done=1    -> 200 [{"id":3,"title":"Подзвонити мамі","done":true}]
done=yes  -> 200 [{"id":3,"title":"Подзвонити мамі","done":true}]
done=off  -> 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
done=так  -> 422 {"detail":[{"type":"bool_parsing","loc":["query","done"],...,"input":"так"}]}
done=     -> 422 {"detail":[{"type":"bool_parsing","loc":["query","done"],...,"input":""}]}
```

| `True` | `False` | `422` |
|---|---|---|
| `true`, `1`, `yes`, `on`, `t`, `y` | `false`, `0`, `no`, `off`, `f`, `n` | усе інше: `так`, порожньо, `2` |

Регістр не важливий: `True`, `TRUE` теж підходять. Повна таблиця — у [Частині III](../02_typing_and_pydantic/pydantic_models.md).

### Пастка: від'ємний `limit` { #negative-limit }

Тип `int` перевіряє лише, що це **число**. А чи розумне воно — ні:

```text
limit=-1 -> 200 [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
```

`result[:-1]` у Python — «усе, крім останнього». Клієнт попросив щось безглузде, а отримав дивну, але «успішну» відповідь. Правило «від 1 до 100» додамо в [розділі 5](05_rules_docs.md) через `Query(ge=1, le=100)`.

??? question "Подумай: `/notes?search=МОЛ` знайде «Купити молоко»?"
    Так: вивід — `search=МОЛ -> 200 [{"id":1,"title":"Купити молоко","done":false}]`. Функція порівнює `search.lower()` з `title.lower()` — пошук без урахування регістру робить Python.

    Запам'ятай цей результат. У [розділі 8](08_raw_sql.md), коли пошук робитиме база SQLite, «МОЛ» уже **не** знайде «молоко» — і ти побачиш, що база має свої правила.

### Звідки FastAPI бере кожен параметр { #where-from }

```mermaid
flowchart TD
    subgraph s1["1. Параметр функції"]
        direction LR
        p["note_id: int<br>search: str = ''"]
    end
    subgraph s2["2. Чи є така назва в шляху?"]
        direction LR
        q{"{note_id}<br>у шляху?"}
    end
    subgraph s3["3. Звідки значення"]
        direction LR
        path["зі шляху<br>/notes/2"]
        query["з рядка запиту<br>?search=мол"]
    end
    s1 --> s2
    q -->|так| path
    q -->|ні, простий тип| query
    class p step;
    class q decision;
    class path,query success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Третє джерело — **тіло запиту** — з'явиться в [розділі 3](03_writing.md): параметр-модель Pydantic FastAPI бере з тіла. Повна таблиця джерел — [Як FastAPI вирішує, звідки взяти параметр](../03_fastapi_core/path_and_query.md#where-from).

## Правило { #rule }

- Ресурс за номером — **параметр шляху**: `@app.get("/notes/{note_id}")` + `note_id: int`. Назви мають збігатися.
- Необов'язкові налаштування — **рядок запиту**: параметр простого типу, якого немає в шляху. Значення за замовчуванням робить його необов'язковим.
- Анотація типу — це перевірка: не той тип → `422`, твій код не викликається. `loc` показує, де помилка.
- «Не знайдено» — `raise HTTPException(status_code=404, detail=...)`, а не `return None`.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| параметр шляху | `path("notes/<int:note_id>/", views.note_detail)` | `@app.get("/notes/{note_id}")` + `note_id: int` |
| тип у шляху | конвертер `<int:...>`; не число — **`404`** (адреса не підійшла) | анотація `: int`; не число — **`422`** з поясненням |
| рядок запиту | `request.GET.get("search", "")` — завжди рядок | `search: str = ""` — уже потрібного типу |
| bool з рядка запиту | `request.GET.get("done") == "true"` — пишеш сам | `done: bool \| None = None` — перетворює Pydantic |
| число з рядка запиту | `int(request.GET.get("limit", 10))` — `ValueError` → `500`, якщо прийшло `abc` | `limit: int = 10` — `abc` → `422` |
| не знайдено | `get_object_or_404(Note, pk=note_id)` або `raise Http404` | `raise HTTPException(status_code=404)` |

У Django ти **сам** дістаєш значення з `request.GET` і сам перетворюєш типи. У FastAPI ти **описуєш** параметр функції, а дістає й перевіряє FastAPI. Як це влаштовано в Django — [маршрутизація URL](https://nikoriak.dev/notes_chat_app/02_django_core/url_routing_full/) і [view](https://nikoriak.dev/notes_chat_app/02_django_core/views_full/) у книзі Notes Chat App.

## Порівняння з попереднім кроком { #diff }

Крок 3 → 4 (`1 file changed, 17 insertions(+), 12 deletions(-)`), головне:

```bash
git diff --no-index examples/notes_api/api_03_path_params/main.py examples/notes_api/api_04_not_found/main.py
```

```diff
-from fastapi import FastAPI
+from fastapi import FastAPI, HTTPException
-    return NOTES.get(note_id)            # немає такого id → None → у JSON це null
+    if note_id not in NOTES:
+        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
+    return NOTES[note_id]
```

Крок 4 → 5 (`1 file changed, 25 insertions(+), 16 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_04_not_found/main.py examples/notes_api/api_05_query_params/main.py
```

```diff
-def list_notes():
-    """Усі нотатки списком."""
-    log_step("ендпоінт list_notes")
-    return list(NOTES.values())
+def list_notes(search: str = "", done: bool | None = None, limit: int = 10):
+    log_step("ендпоінт list_notes", search=search, done=done, limit=limit)
+    result = list(NOTES.values())
+    if search:
+        result = [n for n in result if search.lower() in n["title"].lower()]
+    if done is not None:
+        result = [n for n in result if n["done"] == done]
+    return result[:limit]
```

## Перевір себе { #check }

??? question "1. Функція `def get_note(id: int)`, а декоратор `@app.get("/notes/{note_id}")`. Що буде на `/notes/2`?"
    Назви не збігаються. FastAPI вважатиме `id` параметром **рядка запиту** (у шляху його нема) і обов'язковим (немає значення за замовчуванням). Відповідь — `422` з `loc: ["query", "id"]`, `missing`.

??? question "2. Хто відповів у кожному випадку — FastAPI чи твій код: `/notes/abc`, `/notes/99`, `/nothing`?"
    `/notes/abc` — FastAPI (`422`, тип). `/notes/99` — твій код (`raise HTTPException(404)`). `/nothing` — FastAPI (`404`, такої адреси нема). Перевірити — консоль сервера: чи є рядок `ендпоінт ...` між `──►` і `◄──`.

??? question "3. Чим відрізняються `/notes` і `/notes?done=false`?"
    Перший — `done=None`, фільтра нема: усі нотатки. Другий — `done=False`: лише невиконані. Саме тому тип `bool | None`, а не `bool = False`.

??? question "4. Чи важливий порядок параметрів у `?search=и&limit=2` і `?limit=2&search=и`?"
    Ні. FastAPI шукає параметри за іменем. Обидва запити дали однаковий результат — дві нотатки.

??? question "5. Чому `raise HTTPException`, а не `return {"detail": "..."}`?"
    `return` віддав би `200` з цим словником: клієнт вирішив би, що все добре. `raise` дає статус `404` і перериває функцію (навіть якщо його кинула інша функція, яку ендпоінт викликав).

## Що далі { #next }

**Точка росту.** Тарас уміє читати нотатки. Тепер він хоче **створювати** їх зі свого застосунку — і тут адреси вже не вистачить. [Розділ 3. Пишемо: `POST` і тіло запиту](03_writing.md).

Офіційна документація FastAPI (українською): [Параметри шляху](https://fastapi.tiangolo.com/uk/tutorial/path-params/) — [з типами](https://fastapi.tiangolo.com/uk/tutorial/path-params/#path-parameters-with-types), [перевірка даних](https://fastapi.tiangolo.com/uk/tutorial/path-params/#data-validation); [Параметри запиту](https://fastapi.tiangolo.com/uk/tutorial/query-params/) — [необов'язкові](https://fastapi.tiangolo.com/uk/tutorial/query-params/#optional-parameters), [перетворення типів](https://fastapi.tiangolo.com/uk/tutorial/query-params/#query-parameter-type-conversion); [Обробка помилок: `HTTPException`](https://fastapi.tiangolo.com/uk/tutorial/handling-errors/#use-httpexception).
