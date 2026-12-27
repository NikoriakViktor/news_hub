---
title: "FastAPI POST-запит: приклад з JSON, Pydantic і requests"
description: "POST-запит у FastAPI на прикладі: JSON у тілі, модель Pydantic для входу й окрема для відповіді, код 201 і клієнт на Python з бібліотекою requests."
---

# FastAPI POST-запит: приклад з JSON, Pydantic і requests { #writing }

**Коротко.** Для `POST` опиши вхідний JSON класом від `BaseModel` і постав його типом параметра функції. FastAPI сам прочитає тіло й перевірить поля. Для відповіді зроби другу модель, щоб клієнт бачив лише потрібне. Надіслати запит з Python можна через `requests.post(url, json={...})`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 3 з 24 · [← 2. GET: один запис, 404 і пошук](02_reading.md) · [4. CRUD: PATCH і DELETE →](04_crud.md)
> Код: [`api_06_create`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_06_create), [`api_07_response_model`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_07_response_model), [`client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/client).
> Теорія: [Тіло запиту](../03_fastapi_core/request_body.md), [Моделі Pydantic](../02_typing_and_pydantic/pydantic_models.md), [Модель відповіді](../03_fastapi_core/responses_and_errors.md#response-model), [HTTP-клієнти](../01_http_and_rest/http_clients.md).

> **Що ти винесеш з цього розділу.** Ти створиш нотатку запитом `POST`, опишеш вхідні дані **моделлю Pydantic** `NoteCreate` і побачиш, як FastAPI сам перевіряє тіло запиту. Потім додаси **модель відповіді** `Note`, яка не випускає назовні службові поля. Наприкінці напишеш клієнт на `requests` і на відповідях сервера з'ясуєш, чому нотатку не можна створити, поклавши дані в адресу.

## Де ми зараз { #where-we-are }

Після [розділу 2](02_reading.md) сервер уміє віддавати список з пошуком (`GET /notes?search=...`) і одну нотатку (`GET /notes/{note_id}`, з `404` і `422`). Усе — лише читання.

## Історія: кнопка «Додати» { #story }

У Тарасовому застосунку з'являється кнопка «Додати нотатку». Користувач пише «Купити хліб», натискає — і нотатка має з'явитися на сервері Дмитра.

У Django Дмитро зробив би HTML-форму: `<form method="post">`, поле `title`, кнопка. Браузер сам надіслав би дані, а view прочитала б `request.POST["title"]`. Але Тарасів застосунок — не браузер, і HTML-форм у ньому немає. Він уміє надсилати **JSON**.

??? question "Подумай: чому б не створювати нотатку так: `GET /notes?title=Купити хліб`? Адреса в нас уже вміє нести дані."
    Три причини, від найважливішої:

    1. **`GET` за правилами HTTP — лише читання.** Браузер, проксі, пошуковий робот можуть повторити `GET` будь-коли: підвантажити сторінку заздалегідь, перевірити посилання. Кожен такий повтор створював би нову нотатку.
    2. **Адресу видно всюди**: в історії браузера, у логах сервера, у заголовку `Referer`. Текст нотатки там не повинен лежати.
    3. **Адреса — лише плаский рядок «ім'я=значення»**. Числа, `true`/`false`, вкладені списки в ній — усе текст. JSON у тілі несе структуру й типи.

    Для створення є метод **`POST`**, а дані їдуть у **тілі запиту**. Наприкінці розділу ти перевіриш це на справжньому сервері.

## Ідея: адреса на конверті й лист усередині { #idea }

HTTP-запит — це конверт.

| Конверт | HTTP-запит |
|---|---|
| що зробити: «доставити», «вручити особисто» | метод: `GET`, `POST` |
| адреса на конверті — її бачать усі листоноші | шлях і рядок запиту: `/notes?search=мол` |
| позначка «всередині — лист українською» | заголовок `Content-Type: application/json` |
| лист усередині | **тіло запиту**: `{"title": "Купити хліб"}` |
| бланк, за яким перевіряють лист | модель Pydantic `NoteCreate` |

`GET` — листівка: усе на адресі, конверта нема. `POST` — конверт з листом. FastAPI відкриває конверт, звіряє лист з бланком (`NoteCreate`) і лише тоді передає твоїй функції.

## Крок 6. `POST` і модель `NoteCreate` { #create }

Спершу — **бланк**: що клієнт має надіслати. [`api_06_create/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_06_create/main.py):

```python title="api_06_create/main.py"
from pydantic import BaseModel


class NoteCreate(BaseModel):
    """Що клієнт надсилає, щоб створити нотатку. id не надсилає — його дає сервер."""
    title: str              # обов'язкове: немає значення за замовчуванням
    done: bool = False      # необов'язкове: не прийшло → False


@app.post("/notes", status_code=201)
def create_note(note: NoteCreate):
    """Створити нотатку. Тіло — JSON з полем title (і, за бажанням, done)."""
    log_step("ендпоінт create_note", note=note)
    new_id = max(NOTES, default=0) + 1                   # наступний вільний id
    NOTES[new_id] = {"id": new_id, **note.model_dump()}  # модель → словник
    return NOTES[new_id]
```

Розберемо нове по одному:

| Код | Що означає |
|---|---|
| `class NoteCreate(BaseModel)` | **модель Pydantic**: клас, який описує форму даних полями з типами |
| `title: str` | поле обов'язкове — значення за замовчуванням нема |
| `done: bool = False` | поле необов'язкове — не прийшло, буде `False` |
| `@app.post("/notes")` | та сама адреса, що в `GET /notes`, але **інший метод** — інша вивіска |
| `status_code=201` | у разі успіху відповісти **`201 Created`**, а не `200` |
| `note: NoteCreate` | параметр-модель: FastAPI бере його **з тіла** запиту |
| `note.model_dump()` | модель → звичайний словник `{"title": ..., "done": ...}` |
| `max(NOTES, default=0) + 1` | наступний номер; `default=0` — на випадок порожнього словника |

Тепер у FastAPI **три** джерела параметрів: шлях, рядок запиту і тіло. Правило розширюється так: параметр, анотований **моделлю Pydantic**, береться з тіла.

??? question "Подумай: чому в `NoteCreate` немає поля `id`?"
    Номер дає **сервер**, а не клієнт. Якби `id` був у моделі, Тарас міг би надіслати `{"id": 1, "title": "..."}` і перезаписати чужу нотатку. Модель входу описує лише те, що клієнту **дозволено** надіслати. Що йому повернуть — інша модель (крок 7).

### Результат { #result-6 }

```text
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Купити хліб"}'
{"id":4,"title":"Купити хліб","done":false}
[HTTP 201]
$ curl http://127.0.0.1:8000/notes/4
{"id":4,"title":"Купити хліб","done":false}
[HTTP 200]
```

- `-X POST` — метод; `-H 'Content-Type: application/json'` — позначка на конверті; `-d '...'` — тіло.
- `done` не надіслали — модель підставила `False`.
- Нотатку `4` тепер можна прочитати `GET`-ом — до перезапуску сервера.

У консолі сервера видно і **тіло**, і що отримала функція — уже не словник, а об'єкт моделі:

```text
──► POST /notes   тіло: {"title": "Купити хліб"}
    ендпоінт create_note(note=NoteCreate(title='Купити хліб', done=False))
◄── 201 POST /notes · 9.0 мс
```

### Що, коли лист не за бланком { #validation }

Відповіді на «неправильні листи»:

```text
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"done":true}'
{"detail":[{"type":"missing","loc":["body","title"],"msg":"Field required","input":{"done":true}}]}
[HTTP 422]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Помити посуд","done":"так"}'
{"detail":[{"type":"bool_parsing","loc":["body","done"],"msg":"Input should be a valid boolean, unable to interpret input","input":"так"}]}
[HTTP 422]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"x","done":"yes"}'
{"id":5,"title":"x","done":true}
[HTTP 201]
$ curl -X POST http://127.0.0.1:8000/notes -H 'Content-Type: application/json' -d '{"title":"Поле зайве","color":"red"}'
{"id":6,"title":"Поле зайве","done":false}
[HTTP 201]
```

```text
──► POST /notes   тіло: {"done": true}
◄── 422 POST /notes · 1.0 мс   ← FastAPI відповів сам, наш код не викликався

──► POST /notes   тіло: {"title": "x", "done": "yes"}
    ендпоінт create_note(note=NoteCreate(title='x', done=True))
◄── 201 POST /notes · 1.5 мс

──► POST /notes   тіло: {"title": "Поле зайве", "color": "red"}
    ендпоінт create_note(note=NoteCreate(title='Поле зайве', done=False))
◄── 201 POST /notes · 1.2 мс
```

| Тіло | Відповідь | Чому |
|---|---|---|
| `{"done": true}` | `422`, `missing`, `loc: ["body", "title"]` | немає обов'язкового поля |
| `{"title": "...", "done": "так"}` | `422`, `bool_parsing` | «так» Pydantic не вважає булевим значенням |
| `{"title": "x", "done": "yes"}` | `201`, `done: true` | рядок `"yes"` Pydantic **перетворив** на `True` |
| `{"title": "...", "color": "red"}` | `201`, без `color` | **зайві поля мовчки відкидаються** — у моделі їх нема |

Ще два випадки, які трапляються в житті (через `TestClient`):

```text
тіло {}                    → {'detail': [{'type': 'missing', 'loc': ['body', 'title'], 'msg': 'Field required', 'input': {}}]}
тіло '{"title": "x",'      → {'detail': [{'type': 'json_invalid', 'loc': ['body', 14], 'msg': 'JSON decode error', ...}]}
```

Зламаний JSON — теж `422`, і `loc` показує позицію символу, де розбір зупинився.

??? question "Подумай: `"yes"` став `True`, а зайве поле `color` зникло без помилки. Це добре чи погано?"
    Залежить від API. Типовий режим Pydantic — **поблажливий** (lax): перетворює, що може, і не скаржиться на зайве. Клієнтам так простіше.

    Але Тарас може роками надсилати `"colour"` з помилкою в слові й не знати, що сервер його ігнорує. Модель можна зробити суворою: `model_config = ConfigDict(extra="forbid")` — зайве поле дасть `422`. Про суворий режим — [Частина III: суворий режим](../02_typing_and_pydantic/strict_mode.md) і [Pydantic ConfigDict](../02_typing_and_pydantic/config_dict.md).

## Крок 7. Модель відповіді: що бачить клієнт { #response-model }

Минає тиждень. Дмитро додає в нотатки службове поле `secret` — для себе, не для клієнтів. І з жахом бачить, що `GET /notes/1` віддає його Тарасу: функція повертає весь словник, а FastAPI перетворює на JSON **усе**.

??? question "Подумай: як гарантувати, що назовні піде лише `id`, `title`, `done` — навіть якщо в словнику з'явиться щось ще?"
    Можна в кожній функції вручну збирати новий словник з трьох полів. Але функцій багато, і одну обов'язково забудеш.

    Краще описати **вихід** так само, як описали вхід: модель `Note` з трьома полями. І сказати FastAPI: «перед відправкою пропусти результат через цю модель». Тоді зайве відріжеться в одному місці для всіх.

[`api_07_response_model/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_07_response_model/main.py):

```python title="api_07_response_model/main.py"
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False, "secret": "внутрішнє"},
    # ...
}


class NoteCreate(BaseModel):
    """Вхід: що клієнт надсилає, щоб створити нотатку."""
    title: str
    done: bool = False


class Note(BaseModel):
    """Вихід: нотатка, як її бачить клієнт."""
    id: int
    title: str
    done: bool


@app.get("/notes", response_model=list[Note])
def list_notes(...): ...


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int):
    ...
    return NOTES[note_id]                # словник із secret → FastAPI лишить лише id, title, done


@app.post("/notes", response_model=Note, status_code=201)
def create_note(note: NoteCreate): ...
```

`response_model=Note` у декораторі — **фільтр на виході**: FastAPI бере те, що повернула функція, будує з нього `Note` і відправляє лише поля `Note`. Для списку — `list[Note]`.

### Результат { #result-7 }

```text
у словнику: {'id': 1, 'title': 'Купити молоко', 'done': False, 'secret': 'внутрішнє'}
відповідь:  {'id': 1, 'title': 'Купити молоко', 'done': False}
```

У словнику `secret` є, у відповіді — ні. Ще один подарунок: у `/docs` внизу з'явився розділ **Schemas** — `/openapi.json` тепер описує обидві моделі:

```text
schemas: ['HTTPValidationError', 'Note', 'NoteCreate', 'ValidationError']
```

Тарас бачить у `/docs`, що надсилати (`NoteCreate`) і що отримає (`Note`), — без листування з Дмитром.

Модель відповіді ще й **перевіряє** вихід: якщо функція поверне словник без `title`, клієнт отримає `500`, а в консолі сервера буде `ResponseValidationError`. Краще помилка на сервері, ніж зламані дані в застосунку Тараса. Ти побачиш таку помилку наживо в [розділі 4](04_crud.md#pitfall-null).

### Дві моделі — два напрямки { #two-models }

```mermaid
flowchart TD
    subgraph s1["1. Запит"]
        direction LR
        body["тіло JSON<br>{title, color}"]
    end
    subgraph s2["2. Вхід: NoteCreate"]
        direction LR
        in{"title є?<br>done — bool?"}
        e422["422<br>функцію не викликано"]
    end
    subgraph s3["3. Функція"]
        direction LR
        fn["create_note(note)<br>словник з secret"]
    end
    subgraph s4["4. Вихід: Note"]
        direction LR
        out["лише id, title, done<br>201 JSON"]
    end
    s1 --> s2
    in -->|ні| e422
    in -->|так, зайве відкинуто| fn
    fn --> out
    class body step;
    class in decision;
    class e422 error;
    class fn step;
    class out success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| | `NoteCreate` (вхід) | `Note` (вихід) |
|---|---|---|
| хто заповнює | клієнт | сервер |
| `id` | немає — його дає сервер | є |
| де вказано | тип параметра `note: NoteCreate` | `response_model=Note` |
| що робить FastAPI | перевіряє тіло, `422` при помилці | відрізає зайве, перевіряє вихід |

## Клієнт на Python: `requests` { #client }

Тарас пише застосунок не на Python, але перевіряти API Дмитра зручно саме ним. Бібліотека **`requests`** — найпопулярніший HTTP-клієнт Python: те саме, що `curl`, але з коду.

Скрипт [`client/requests_notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/client/requests_notes.py) перевіряє `/health`, тому запускай його проти [`api_12_project`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_12_project) — повної версії API, до якої ми дійдемо в [розділі 7](07_project.md). Ендпоінти ті самі, що ти вже знаєш:

```bash
cd examples/notes_api/api_12_project && fastapi dev     # перший термінал
cd examples/notes_api/client
pip install -r requirements.txt
python requests_notes.py                                 # другий термінал
```

Три способи передати дані в `requests`:

| Аргумент | Куди кладе дані | `Content-Type` | Для чого |
|---|---|---|---|
| `params={"search": "мол"}` | в **адресу**: `?search=мол` | — | `GET`: пошук, фільтри |
| `json={"title": "..."}` | у **тіло**, як JSON | `application/json` | `POST`/`PATCH` до FastAPI |
| `data={"title": "..."}` | у **тіло**, як HTML-форма | `application/x-www-form-urlencoded` | сайти з формами (Django) |

### Правильні запити { #client-ok }

```python
requests.get(f"{BASE}/notes", params={"search": "мол", "limit": 5})
requests.post(f"{BASE}/notes", json={"title": "Купити хліб"})
```

Вивід:

```text
=== 1. GET: дані в адресі — params=
  ЗАПИТ     GET http://127.0.0.1:8000/notes?search=мол&limit=5
            тіла немає
  ВІДПОВІДЬ 200 OK: [{"id": 1, "title": "Купити молоко", "done": false}]

=== 2. POST: дані в тілі — json=
  ЗАПИТ     POST http://127.0.0.1:8000/notes
            Content-Type: application/json
            тіло: {"title": "Купити хліб"}
  ВІДПОВІДЬ 201 Created: {"id": 4, "title": "Купити хліб", "done": false}
```

`params=` сам зібрав рядок запиту й закодував кирилицю. `json=` сам перетворив словник на JSON і поставив `Content-Type`.

### Чотири спроби «не так» { #client-wrong }

Тепер перевіримо питання з початку розділу на справжньому сервері:

```python
requests.get(f"{BASE}/notes", params={"title": "Купити сир"})       # 3. GET з ?title=
requests.post(f"{BASE}/notes", params={"title": "Купити сир"})      # 4. POST, дані в адресі
requests.post(f"{BASE}/notes", data={"title": "Купити сир"})        # 5. POST з формою
requests.put(f"{BASE}/notes/{note_id}", json={"title": "Нове"})     # 6. не той метод
```

```text
=== 3. Спроба: GET /notes?title=... — чи створить нотатку?
  ЗАПИТ     GET http://127.0.0.1:8000/notes?title=Купити+сир
            тіла немає
  ВІДПОВІДЬ 200 OK: [{"id": 1, "title": "Купити молоко", "done": false}, {"id": 2, "title": "Вивчити FastAPI", "done": false}, {"id": 3, "title": "Подзвонити мамі", "done": true}, {"id": 4, "title": "Купити хліб", "done": false}]
  нотаток до: 4, після: 4

=== 4. Спроба: POST, але дані в адресі — params=
  ЗАПИТ     POST http://127.0.0.1:8000/notes?title=Купити+сир
            тіла немає
  ВІДПОВІДЬ 422 Unprocessable Entity: {"detail": [{"type": "missing", "loc": ["body"], "msg": "Field required", "input": null}]}

=== 5. Спроба: POST з формою — data=
  ЗАПИТ     POST http://127.0.0.1:8000/notes
            Content-Type: application/x-www-form-urlencoded
            тіло: title=Купити сир
  ВІДПОВІДЬ 422 Unprocessable Entity: {"detail": [{"type": "model_attributes_type", "loc": ["body"], "msg": "Input should be a valid dictionary or object to extract fields from", "input": "title=%D0%9A%D1%83%D0%BF%D0%B8%D1%82%D0%B8+%D1%81%D0%B8%D1%80"}]}

=== 6. Спроба: не той метод — PUT
  ЗАПИТ     PUT http://127.0.0.1:8000/notes/4
            Content-Type: application/json
            тіло: {"title": "Нове"}
  ВІДПОВІДЬ 405 Method Not Allowed: {"detail": "Method Not Allowed"}
```

| Спроба | Відповідь | Що сталося |
|---|---|---|
| 3. `GET` з `?title=` | `200`, нотаток **4 → 4** | `GET /notes` — це список. Невідомий параметр `title` FastAPI просто **ігнорує**. Нічого не створено, і помилки теж нема — найпідступніший випадок |
| 4. `POST` з `params=` | `422`, `loc: ["body"]`, `missing` | `POST` прийшов на правильну вивіску, але **конверт порожній**: дані на адресі, а FastAPI чекає їх у тілі |
| 5. `POST` з `data=` | `422`, `model_attributes_type` | тіло є, але це **форма** `title=...`, а не JSON. Pydantic не зміг зробити з рядка об'єкт |
| 6. `PUT` | `405 Method Not Allowed` | адреса `/notes/4` існує, але вивіски `PUT` над нею нема. Не `404`: двері є, але не для цього дієслова |

Висновок, перевірений на сервері: **`POST` до FastAPI = `json=`**. Дані в адресі для створення не працюють ні з `GET`, ні з `POST`.

??? question "Подумай: чому спроба 3 дала `200`, а не помилку? Це ж явно не те, що хотів клієнт."
    Сервер не знає, чого хотів клієнт. Він бачить `GET /notes` — законний запит списку. Параметри рядка запиту, яких функція не оголосила, FastAPI не перевіряє й не вважає помилкою. Тож клієнт отримав список і вирішив би, що все добре.

    Тому «створив?» перевіряють за **статусом** (`201`) і за **відповіддю** (є `id`), а не за тим, що «помилки не було». Скрипт рахує нотатки до й після — 4 і 4.

??? question "Подумай: а як прийняти саме HTML-форму, якщо дуже треба?"
    Для форм у FastAPI є окремий маркер `Form()` і бібліотека `python-multipart`: [Дані форми](https://fastapi.tiangolo.com/uk/tutorial/request-forms/). Але API для застосунків майже завжди приймає JSON.

## Правило { #rule }

- Створення — `@app.post`, дані в **тілі** JSON, успіх — `201`.
- Вхід описує модель Pydantic (`NoteCreate`): параметр-модель FastAPI бере з тіла й перевіряє. Помилка → `422` з `loc: ["body", ...]`.
- Вихід описує модель відповіді (`response_model=Note`): зайве відрізається, вихід перевіряється.
- У `requests`: `params=` — в адресу, `json=` — у тіло JSON, `data=` — у тіло форми. До FastAPI — `json=`.
- Невідомі параметри рядка запиту й зайві поля тіла FastAPI мовчки ігнорує — перевіряй статус і відповідь.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| що приймаємо | HTML-форма, `request.POST` | JSON, модель Pydantic |
| опис вхідних даних | `forms.Form` / `ModelForm` | `class NoteCreate(BaseModel)` |
| перевірка | `form.is_valid()`, викликаєш сам | автоматично, до виклику функції |
| помилки перевірки | `form.errors` у шаблоні, статус `200` зі сторінкою | `422` з JSON `detail` |
| що повертаємо | `redirect(...)` або сторінка | `201` і JSON нової нотатки |
| що віддати назовні | шаблон показує, що вирішиш | `response_model=Note` |
| захист від чужих форм | CSRF-токен | не потрібен для JSON-API (авторизація — інша тема) |

`NoteCreate` — це Django-форма для JSON: поля, типи, обов'язковість, перевірка. Різниця в тому, що `is_valid()` FastAPI викликає за тебе. Як ту саму нотатку створює Django — [ModelForm і CRUD](https://nikoriak.dev/notes_chat_app/tutorials/02_first_model/modelform_and_crud/) і [форми Django](https://nikoriak.dev/notes_chat_app/04_forms_and_validation/django_forms_full/) у книзі Notes Chat App.

## Порівняння з попереднім кроком { #diff }

Крок 5 → 6 (`1 file changed, 31 insertions(+), 20 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_05_query_params/main.py examples/notes_api/api_06_create/main.py
```

```diff
+from pydantic import BaseModel
+class NoteCreate(BaseModel):
+    title: str              # обов'язкове: немає значення за замовчуванням
+    done: bool = False      # необов'язкове: не прийшло → False
+@app.post("/notes", status_code=201)
+def create_note(note: NoteCreate):
+    log_step("ендпоінт create_note", note=note)
+    new_id = max(NOTES, default=0) + 1
+    NOTES[new_id] = {"id": new_id, **note.model_dump()}
+    return NOTES[new_id]
```

Крок 6 → 7 (`1 file changed, 30 insertions(+), 25 deletions(-)`):

```bash
git diff --no-index examples/notes_api/api_06_create/main.py examples/notes_api/api_07_response_model/main.py
```

```diff
-    1: {"id": 1, "title": "Купити молоко", "done": False},
+    1: {"id": 1, "title": "Купити молоко", "done": False, "secret": "внутрішнє"},
+class Note(BaseModel):
+    id: int
+    title: str
+    done: bool
-@app.get("/notes")
+@app.get("/notes", response_model=list[Note])
-@app.get("/notes/{note_id}")
+@app.get("/notes/{note_id}", response_model=Note)
-@app.post("/notes", status_code=201)
+@app.post("/notes", response_model=Note, status_code=201)
```

## Перевір себе { #check }

??? question "1. Звідки FastAPI бере параметр `note: NoteCreate` — зі шляху, з рядка запиту чи з тіла? А `note_id: int`?"
    `note: NoteCreate` — з тіла (анотація — модель Pydantic). `note_id: int` — зі шляху, якщо в шляху є `{note_id}`, інакше з рядка запиту.

??? question "2. Клієнт надіслав `{"title": 123}`. Що буде?"
    `422`, `string_type`: Pydantic у звичайному режимі **не** перетворює число на рядок для поля `str`. (А от рядок `"yes"` на `bool` — перетворює.)

??? question "3. Чому `POST` з `params={"title": ...}` дав `422` з `loc: ["body"]`, а не `["body", "title"]`?"
    Тіла не було взагалі. FastAPI не дійшов до перевірки полів: бракує самого тіла цілком.

??? question "4. Ти прибрав `response_model=Note`, а функція повертає словник з `secret`. Що побачить клієнт?"
    Увесь словник, разом із `secret`. Без моделі відповіді FastAPI перетворює на JSON усе, що повернула функція.

??? question "5. Що означають `405` і `404` і чим вони відрізняються?"
    `404` — такої адреси немає. `405` — адреса є, але цей метод на ній не підтримується (`PUT` на `/notes/4`, де є лише `GET`, `PATCH`, `DELETE`).

## Що далі { #next }

**Точка росту.** Тарас створює нотатки. Але користувач поставив галочку «виконано» — і змінити нотатку нема як. А помилкову нотатку — не видалити. [Розділ 4. Змінюємо й видаляємо: `PATCH` і `DELETE`](04_crud.md).

Офіційна документація FastAPI (українською): [Тіло запиту](https://fastapi.tiangolo.com/uk/tutorial/body/) — [модель даних](https://fastapi.tiangolo.com/uk/tutorial/body/#create-your-data-model), [результат](https://fastapi.tiangolo.com/uk/tutorial/body/#results); [Модель відповіді](https://fastapi.tiangolo.com/uk/tutorial/response-model/) — [параметр `response_model`](https://fastapi.tiangolo.com/uk/tutorial/response-model/#response-model-parameter); [Код статусу відповіді](https://fastapi.tiangolo.com/uk/tutorial/response-status-code/). Бібліотека `requests`: [Quickstart](https://requests.readthedocs.io/en/latest/user/quickstart/) — [параметри в адресі](https://requests.readthedocs.io/en/latest/user/quickstart/#passing-parameters-in-urls), [складніші `POST`](https://requests.readthedocs.io/en/latest/user/quickstart/#more-complicated-post-requests).
