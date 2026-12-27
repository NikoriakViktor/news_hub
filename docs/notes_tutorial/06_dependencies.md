---
title: "FastAPI Depends на прикладі: спільна перевірка і yield"
description: "Приклад Depends у FastAPI: одна функція знаходить запис або дає 404 для трьох ендпоінтів, ланцюжок залежностей, yield, кеш і підміна в тестах."
---

# FastAPI Depends на прикладі: спільна перевірка і yield { #dependencies }

**Коротко.** Коли та сама перевірка повторюється в кількох ендпоінтах, винеси її у функцію й підключи через `Depends`. FastAPI викличе її до ендпоінта й передасть готовий результат, наприклад уже знайдену нотатку. Якщо у функції є `yield`, код після нього закриє ресурс.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 6 з 24 · [← 5. Валідація: Field і Query](05_rules_docs.md) · [7. Проєкт з кількох файлів →](07_project.md)
> Код: [`api_10_depends/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_10_depends/main.py), [`api_11_depends_chain/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/main.py), [тести кроку 11](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/tests/test_main.py).
> Теорія: [Що таке Dependency Injection: Depends у FastAPI](../03_fastapi_core/dependencies.md), [підзалежності](../03_fastapi_core/dependencies.md#sub-dependencies), [`yield`](../03_fastapi_core/dependencies.md#yield), [час життя залежностей](../03_fastapi_core/dependencies_lifecycle.md).

> **Що ти винесеш з цього розділу.** Ти навчишся виносити спільну роботу «перед ендпоінтом» у **залежність**: FastAPI сам викличе функцію `get_note_or_404` і передасть ендпоінту вже знайдену нотатку. Ти розрізниш два схожі інструменти — залежність (щось **зробити**) і модель параметрів (щось **зібрати**). Потім побудуєш ланцюжок «ендпоінт ← нотатка ← сховище», побачиш порядок викликів у консолі, зрозумієш `yield` як «відкрити → віддати → закрити», кеш у межах запиту і підміну залежності в тестах.

## Де ми зараз { #where }

Після [розділу 5](05_rules_docs.md) API нотаток має правила для даних і зрозумілу документацію `/docs`. У коді кроку 9 є функція-помічник:

```python
def find_note(note_id: int) -> dict:
    """Нотатка за id або 404."""
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

і три ендпоінти, які її викликають: `get_note`, `update_note`, `delete_note`.

## Історія: забута перевірка { #story }

Тарас просить новий ендпоінт: «Дай окремо список виконаних — `GET /done`, теж зі сторінками `skip` і `limit`». А ще він хоче `GET /notes/{id}/share` — поділитися нотаткою.

Дмитро копіює ендпоінт, змінює кілька рядків... і забуває виклик `find_note`. На `/notes/99/share` замість акуратного `404` вилітає `KeyError` — і Тарас отримує `500 Internal Server Error`.

А параметри `skip`/`limit` з правилами `ge=0`, `ge=1, le=100` він уже двічі скопіював з `list_notes`. Змінить ліміт на 50 в одному місці — у другому залишиться 100.

??? question "Подумай: що спільного в цих двох проблемах? І чим вони відрізняються?"
    Спільне: **той самий код повторюється** в кількох ендпоінтах, і про кожне повторення треба пам'ятати.

    Різниця важлива:

    - `find_note` **робить** роботу: шукає в сховищі, може кинути `404`. Це дія перед ендпоінтом.
    - `skip` і `limit` нічого не роблять — це лише **набір параметрів з правилами**, який треба зібрати з рядка запиту.

    Для двох різних проблем FastAPI має два різні інструменти: **залежність** і **модель параметрів**.

## Ідея: асистент хірурга { #idea }

Хірург не бігає по лікарні за інструментами. Перед операцією асистент готує стіл: знаходить потрібне, перевіряє, стерилізує. Хірург просто простягає руку — і отримує готовий інструмент. Якщо потрібного інструмента немає, асистент скасовує операцію ще до того, як хірург увійшов.

??? question "Подумай: хто в цій аналогії ендпоінт, хто залежність, а хто — FastAPI?"
    **Ендпоінт** — хірург: робить головну роботу і отримує все готове. **Залежність** (`get_note_or_404`) — асистент: знаходить нотатку або скасовує все з `404`. **FastAPI** — порядок у лікарні, який гарантує, що асистент завжди працює **до** хірурга. Забути покликати асистента неможливо: він вписаний у «картку операції» — у підпис функції.

## Теорія: залежність { #dependency }

### Залежність — звичайна функція { #plain-function }

```python
def get_note_or_404(note_id: int) -> dict:
    """Нотатка за `note_id` зі шляху. Немає — 404, і ендпоінт навіть не викликається."""
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

Нічого особливого: функція, параметр, `return`. Особливе — у тому, **як її підключають**:

```python
NoteDep = Annotated[dict, Depends(get_note_or_404)]

@app.get("/notes/{note_id}")
def get_note(note: NoteDep):
    return note
```

Прочитаймо запис:

```text
NoteDep = Annotated[ dict,  Depends(get_note_or_404) ]
                     ^ тип результату  ^ «перед ендпоінтом виклич цю функцію, її результат — сюди»
```

`NoteDep` — просто коротке ім'я (псевдонім), щоб не писати `Annotated[...]` у кожному ендпоінті. Так радить офіційна документація FastAPI.

Що відбувається на запит `GET /notes/2`:

1. FastAPI бачить у `get_note` параметр `note` з `Depends(get_note_or_404)`.
2. Дивиться на параметри **самої залежності**: `note_id: int`. У шляху є `{note_id}` — бере звідти, перевіряє тип.
3. Викликає `get_note_or_404(note_id=2)`.
4. Результат — словник нотатки — передає в `get_note(note=...)`.
5. Якщо залежність кинула `HTTPException(404)` — ендпоінт **не викликається**, клієнт одразу отримує `404`.

Важливе спостереження: параметри залежності FastAPI заповнює **за тими самими правилами**, що й параметри ендпоінта — зі шляху, з рядка запиту, з тіла, з інших залежностей.

### Модель параметрів — не залежність { #query-model }

Для `skip` і `limit` нічого робити не треба — лише зібрати їх з правилами в одне місце:

```python
class Pagination(BaseModel):
    """Сторінка списку: ?skip=&limit=. Правила описані ОДИН раз."""
    skip: int = Field(0, ge=0, description="скільки нотаток пропустити")
    limit: int = Field(10, ge=1, le=100, description="скільки нотаток віддати (1–100)")


PageParams = Annotated[Pagination, Query()]
```

`Query()` тут каже: «поля цієї моделі беруться з **рядка запиту**». Без `Query()` модель Pydantic FastAPI шукав би в тілі запиту — як `NoteCreate` у `POST`.

| | Залежність | Модель параметрів |
|---|---|---|
| що це | функція | клас Pydantic |
| коли | треба **щось зробити**: знайти, перевірити, відкрити з'єднання | треба **зібрати** кілька параметрів з правилами |
| може кинути `404`, звернутись до сховища | так | ні — лише перевірка правил полів (`422`) |
| запис | `Annotated[dict, Depends(get_note_or_404)]` | `Annotated[Pagination, Query()]` |
| у кроці 10 | `NoteDep` | `PageParams` |

??? question "Подумай: можна ж і `Pagination` зробити залежністю — функцією `def get_page(skip: int = 0, limit: int = 10)`. Чому модель краща?"
    Працювало б, але це функція, яка нічого не робить, крім `return`. Модель коротша, правила записані в `Field` поруч з полями, а в ендпоінті ти отримуєш об'єкт з підказками редактора: `page.skip`, `page.limit`. Офіційна документація FastAPI так і радить: групу параметрів запиту — моделлю, а залежність — для дії.

## Зміна в коді: крок 10 { #change-10 }

[`api_10_depends/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_10_depends/main.py):

```python
def get_note_or_404(note_id: int) -> dict:
    """Нотатка за `note_id` зі шляху. Немає — 404, і ендпоінт навіть не викликається."""
    log_step("залежність get_note_or_404", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]


@app.get("/notes", response_model=list[Note], tags=["notes"], summary="Список нотаток")
def list_notes(page: PageParams, search: str = ""):
    result = [n for n in NOTES.values() if search.lower() in n["title"].lower()]
    return result[page.skip:page.skip + page.limit]


@app.get("/done", response_model=list[Note], tags=["notes"], summary="Виконані нотатки")
def list_done(page: PageParams):
    result = [n for n in NOTES.values() if n["done"]]
    return result[page.skip:page.skip + page.limit]


@app.get("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Одна нотатка")
def get_note(note: NoteDep):
    return note


@app.patch("/notes/{note_id}", response_model=Note, tags=["notes"], summary="Змінити нотатку")
def update_note(changes: NoteUpdate, note: NoteDep):
    note.update(changes.model_dump(exclude_unset=True))
    return note
```

Ендпоінти стали коротшими: жодного `find_note(...)` і жодного `if`. `update_note` отримує два параметри з **різних** джерел: `changes` — з тіла (модель), `note` — з залежності.

Звідки що береться:

```text
GET    /notes          ← page: Pagination          ← ?skip=&limit= (модель параметрів)
GET    /done           ← page: Pagination          ← ?skip=&limit= (модель параметрів)
GET    /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)
PATCH  /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)   + тіло NoteUpdate
DELETE /notes/{id}     ← note ← get_note_or_404    ← note_id (зі шляху)
```

## Результат: крок 10 { #result-10 }

Відповіді (`fastapi dev` з папки `api_10_depends`, 2026-12-18):

```text
GET /notes?limit=2        -> [{"id":1,"title":"Купити молоко","done":false},{"id":2,"title":"Вивчити FastAPI","done":false}]
GET /notes?skip=1&limit=1 -> [{"id":2,"title":"Вивчити FastAPI","done":false}]
GET /done?limit=0         -> {"detail":[{"type":"greater_than_equal","loc":["query","limit"],"msg":"Input should be greater than or equal to 1","input":"0","ctx":{"ge":1}}]}
GET /notes/99             -> {"detail":"Нотатку 99 не знайдено"}
GET /notes/2              -> {"id":2,"title":"Вивчити FastAPI","done":false}
PATCH /notes/99           -> {"detail":"Нотатку 99 не знайдено"}
```

Консоль сервера:

```text
──► GET /notes?skip=1&limit=1
    ендпоінт list_notes(page=Pagination(skip=1, limit=1), search='')
◄── 200 GET /notes?skip=1&limit=1 · 0.9 мс

──► GET /done?limit=0
◄── 422 GET /done?limit=0 · 1.4 мс   ← FastAPI відповів сам, наш код не викликався

──► GET /notes/99
    залежність get_note_or_404(note_id=99)
◄── 404 GET /notes/99 · 1.4 мс

──► GET /notes/2
    залежність get_note_or_404(note_id=2)
    ендпоінт get_note(note={'id': 2, 'title': 'Вивчити FastAPI', 'done': False})
◄── 200 GET /notes/2 · 1.0 мс

──► PATCH /notes/99   тіло: {"done": true}
    залежність get_note_or_404(note_id=99)
◄── 404 PATCH /notes/99 · 1.9 мс
```

Три речі, які тут видно:

1. `page=Pagination(skip=1, limit=1)` — ендпоінт отримав **готовий об'єкт**, зібраний з `?skip=1&limit=1`.
2. Правило `limit ≥ 1` спрацювало і для `/done`, хоча там його ніхто не писав: воно живе в моделі.
3. На `/notes/99` працює лише залежність; рядка `ендпоінт get_note` немає. Асистент скасував операцію.

У `/docs` ендпоінт `GET /notes` показує окремі параметри `skip`, `limit`, `search` — FastAPI «розгорнув» модель `Pagination` (фрагмент `/openapi.json`):

```text
('skip',   'query', {'type': 'integer', 'minimum': 0, 'default': 0, …})
('limit',  'query', {'type': 'integer', 'maximum': 100, 'minimum': 1, 'default': 10, …})
('search', 'query', {'type': 'string', 'default': '', …})
```

## Історія далі: звідки береться сховище? { #story-chain }

Дмитро задоволений, але бачить нову проблему. `get_note_or_404` бере нотатки з глобальної змінної `NOTES`. Колись замість словника буде база даних. А ще Дмитро хоче тести, у яких сховище — інше, тестове, щоб не псувати справжні дані.

??? question "Подумай: як зробити, щоб `get_note_or_404` не знала, звідки беруться нотатки?"
    Нехай сховище їй **дають**, а не вона його шукає. Тобто сховище — теж залежність: `get_storage`. А `get_note_or_404` сама **залежить** від `get_storage`. Виходить ланцюжок: ендпоінт ← нотатка ← сховище. Поміняєш `get_storage` (на базу, на тестові дані) — решта ланцюжка не зміниться.

## Теорія: ланцюжок, `yield`, кеш, підміна { #chain-theory }

### Залежність від залежності { #sub-dependencies }

Залежність може мати свої залежності — так само, як ендпоінт:

```python
def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]
```

FastAPI будує дерево і розв'язує його знизу вгору: спершу найглибші залежності, потім ті, що від них залежать, і наостанок — ендпоінт.

```text
get_note (ендпоінт)
└── note    ← get_note_or_404
              ├── note_id   ← шлях /notes/{note_id}
              └── storage   ← get_storage   (відкрити → yield → закрити)
```

### `yield`: відкрити → віддати → закрити { #yield }

Деякі ресурси треба не лише **видати**, а й **закрити** після роботи: з'єднання з базою, файл, сесію. Для цього залежність пишуть з `yield` замість `return`:

```python
def get_storage() -> Iterator[dict[int, dict]]:
    log("get_storage: відкрили")
    try:
        yield NOTES                      # ← значення для ендпоінта; тут функція «засинає»
    finally:
        log("get_storage: закрили")      # ← виконається, коли ендпоінт завершився
```

| Частина | Коли виконується |
|---|---|
| код **до** `yield` | перед ендпоінтом — «відкрити» |
| значення після `yield` | передається ендпоінту (і іншим залежностям) |
| код **після** `yield` | коли запит оброблено — «закрити» |
| `try/finally` навколо `yield` | «закрити» спрацює навіть після помилки (наприклад, `404`) |

Ти вже бачив такий запис у Python: `with open(...) as f:` теж «відкриває, віддає, закриває». Залежність з `yield` — те саме, лише «з» керує FastAPI.

### Кеш у межах одного запиту { #cache }

`delete_note` потребує і нотатку, і сховище:

```python
@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note: NoteDep, storage: StorageDep):
    del storage[note["id"]]
```

`get_storage` потрібна двічі: для `get_note_or_404` і для самого ендпоінта. FastAPI викличе її **один раз** і віддасть обом той самий результат. Це важливо: інакше в одному запиті відкрилось би два з'єднання з базою, і нотатка знайшлась би в одному, а видалялась би в іншому.

### Підміна в тестах: `dependency_overrides` { #overrides }

Оскільки сховище видає залежність, тест може сказати FastAPI: «замість `get_storage` викликай ось це»:

```python
module.app.dependency_overrides[module.get_storage] = lambda: {7: {"id": 7, "title": "Тестова", "done": False}}
c = TestClient(module.app)
assert c.get("/notes").json() == [{"id": 7, "title": "Тестова", "done": False}]
assert c.get("/notes/1").status_code == 404               # справжніх нотаток тест не бачить
```

`get_note_or_404` навіть не знає, що сховище підмінили: вона отримує те, що їй дали. Так у тестах підставляють тестову базу замість справжньої.

## Зміна в коді: крок 11 { #change-11 }

[`api_11_depends_chain/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_11_depends_chain/main.py). Щоб побачити порядок викликів, у кроці є навчальний журнал `EVENTS` і ендпоінт `GET /events`, який показує журнал попереднього запиту.

```python
def get_storage() -> Iterator[dict[int, dict]]:
    """Видати сховище на час одного запиту."""
    EVENTS.clear()                       # новий запит — новий журнал
    log("get_storage: відкрили")
    try:
        yield NOTES
    finally:                             # без finally «закрили» не спрацює, якщо була помилка (404)
        log("get_storage: закрили")


StorageDep = Annotated[dict[int, dict], Depends(get_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    """Нотатка за `note_id` зі шляху. Сховище отримує від get_storage — сама його не шукає."""
    log("get_note_or_404")
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]
```

Трасування `GET /notes/1` — той самий порядок, що в коді:

```mermaid
flowchart TD
    subgraph s1["1. Запит GET /notes/1"]
        direction LR
        r["FastAPI будує дерево:<br>get_note ← note ← storage"]
    end
    subgraph s2["2. Найглибша залежність"]
        direction LR
        st["get_storage:<br>код до yield — відкрили"] --> y["yield NOTES"]
    end
    subgraph s3["3. Залежність від залежності"]
        direction LR
        g["get_note_or_404(note_id=1,<br>storage=NOTES)"] --> f{"1 у storage?"}
    end
    subgraph s4["4. Ендпоінт"]
        direction LR
        e["get_note(note=…)<br>повертає нотатку"]
    end
    subgraph s5["5. Після ендпоінта"]
        direction LR
        cl["get_storage: код після yield<br>(finally) — закрили"]
    end
    err["404 Нотатку не знайдено"]
    s1 --> s2 --> s3
    f -- так --> s4
    f -- ні --> err
    s4 --> s5
    err --> s5
    class r,st,y,g,e step;
    class f decision;
    class cl success;
    class err error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

## Результат: крок 11 { #result-11 }

Справжній журнал (`fastapi dev` з папки `api_11_depends_chain`, 2026-12-18):

```text
GET /notes/1  -> {"id":1,"title":"Купити молоко","done":false}
GET /events   -> ["get_storage: відкрили","get_note_or_404","ендпоінт get_note","get_storage: закрили"]

GET /notes/99 -> {"detail":"Нотатку 99 не знайдено"}
GET /events   -> ["get_storage: відкрили","get_note_or_404","get_storage: закрили"]

DELETE /notes/1 -> 204
GET /events   -> ["get_storage: відкрили","get_note_or_404","ендпоінт delete_note","get_storage: закрили"]
```

Консоль сервера для тих самих запитів:

```text
──► GET /notes/1
    get_storage: відкрили
    get_note_or_404
    ендпоінт get_note
◄── 200 GET /notes/1 · 7.6 мс
    get_storage: закрили

──► GET /notes/99
    get_storage: відкрили
    get_note_or_404
    get_storage: закрили
◄── 404 GET /notes/99 · 1.4 мс

──► DELETE /notes/1
    get_storage: відкрили
    get_note_or_404
    ендпоінт delete_note
◄── 204 DELETE /notes/1 · 2.5 мс
    get_storage: закрили
```

Що тут видно:

1. **Порядок** — від найглибшої залежності до ендпоінта, «закрили» — наостанок.
2. **`finally` працює**: на `404` ендпоінта немає, але «закрили» є. Без `try/finally` ресурс лишився б відкритим.
3. **Кеш**: у `DELETE` сховище потрібне двічі, а «відкрили» — один раз.
4. **Коли саме «закрили»**: при успіху — **після** `◄──`, тобто вже після того, як відповідь пішла клієнту. Це поведінка за замовчуванням (`scope="request"`). При помилці `404` — до відповіді, бо виняток проходить крізь `yield`. Детально про `scope` — у [теорії](../03_fastapi_core/dependencies_lifecycle.md#yield-timing).

Тести кроку 11 перевіряють усе це (`pytest -q` у папці кроку → `4 passed`): порядок, «закрили» після `404`, один виклик `get_storage` на `DELETE` і підміну через `dependency_overrides`.

## Правило { #rule }

> **Треба щось зробити перед ендпоінтом — залежність. Треба зібрати параметри — модель параметрів.** Залежність пиши звичайною функцією і підключай псевдонімом `XDep = Annotated[T, Depends(get_x)]`. Ресурс, який треба закрити, видавай через `yield` у `try/finally`. Ланцюжок «ендпоінт ← нотатка ← сховище» дає одне місце, де міняється джерело даних, — і одне місце для підміни в тестах.

## Як це в Django { #django }

| Що | Django | FastAPI |
|---|---|---|
| «знайди або 404» | `get_object_or_404(Note, pk=pk)` — **викликаєш сам** у кожній view | `note: NoteDep` у підписі — FastAPI викликає сам |
| спільні параметри сторінки | `Paginator`, `?page=` — читаєш з `request.GET` у view; у DRF — `pagination_class` | модель `Pagination` + `Annotated[..., Query()]` |
| дія перед усіма view | middleware, декоратори `@login_required` | залежність у ендпоінті, роутері або всьому застосунку |
| перевірка доступу | `permission_classes = [IsAuthenticated]` (DRF) | залежність, яка кидає `401`/`403` |
| з'єднання з базою на запит | Django відкриває і закриває сам | залежність з `yield` (побачиш у [розділі 8](08_raw_sql.md)) |
| підміна в тестах | `override_settings`, `mock.patch` | `app.dependency_overrides[get_x] = ...` |

`get_object_or_404` у Django — найближчий родич `get_note_or_404`. Різниця в тому, хто його викликає: у Django — ти в кожній view, у FastAPI — фреймворк за підписом функції. Забути неможливо. Як це в Django-книзі — [views](https://nikoriak.dev/notes_chat_app/02_django_core/views_full/) і [дозволи](https://nikoriak.dev/notes_chat_app/07_auth_and_security/permissions_full/).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index examples/notes_api/api_09_validation_docs/main.py examples/notes_api/api_10_depends/main.py
git diff --no-index examples/notes_api/api_10_depends/main.py examples/notes_api/api_11_depends_chain/main.py
```

- **9 → 10:** `find_note` → залежність `get_note_or_404` + `NoteDep`; параметри `limit` у функції → модель `Pagination` + `PageParams`; новий ендпоінт `GET /done`; ендпоінти без `find_note(...)`.
- **10 → 11:** нова залежність `get_storage` з `yield`; `get_note_or_404` отримує `storage: StorageDep` замість глобального `NOTES`; журнал `EVENTS` і `GET /events`; тести з `dependency_overrides`.

## Перевір себе { #check }

??? question "1. У `update_note(changes: NoteUpdate, note: NoteDep)` звідки береться кожен параметр?"
    `changes` — модель Pydantic без `Depends` і без `Query()` → з **тіла** запиту. `note` — з залежності `get_note_or_404`, яка, у свою чергу, бере `note_id` зі **шляху**.

??? question "2. Що буде, якщо прибрати `try/finally` в `get_storage` і запитати `/notes/99`?"
    `404` клієнт отримає так само, але рядка «get_storage: закрили» не буде: виняток з `get_note_or_404` проходить крізь `yield`, і код після нього без `finally` не виконується. Для справжнього з'єднання з базою це означало б, що воно лишилось відкритим.

??? question "3. Чому `Pagination` потребує `Query()`, а `NoteUpdate` — ні?"
    Модель Pydantic у параметрі ендпоінта FastAPI за замовчуванням шукає в **тілі**. Для `NoteUpdate` так і треба. А поля `Pagination` мають прийти з рядка запиту — `Query()` змінює джерело.

??? question "4. У тесті підмінили `get_storage`. Чи треба підміняти ще й `get_note_or_404`?"
    Ні. `get_note_or_404` отримує сховище від `get_storage`. Підмінили нижній рівень ланцюжка — увесь ланцюжок вище бачить тестові дані.

## Що далі { #next }

**Точка росту.** Ланцюжок залежностей готовий, але файл `main.py` уже на півтори сотні рядків: моделі, сховище, залежності, ендпоінти, журнал — усе разом. І `get_storage` відкривається на **кожен** запит, хоча словник один на весь сервер. У [розділі 7](07_project.md) Дмитро розкладе код на файли, як у справжньому проєкті, і зробить сховище одним на весь час роботи сервера.

**Офіційна документація FastAPI:**

- [Залежності](https://fastapi.tiangolo.com/uk/tutorial/dependencies/) — `Depends`, псевдонім `Annotated`.
- [Підзалежності](https://fastapi.tiangolo.com/uk/tutorial/dependencies/sub-dependencies/) — ланцюжок і кеш.
- [Залежності з `yield`](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/) — `try/finally`.
- [Моделі параметрів запиту](https://fastapi.tiangolo.com/uk/tutorial/query-param-models/) — `Annotated[Модель, Query()]`.
- [Тестування залежностей з перевизначеннями](https://fastapi.tiangolo.com/uk/advanced/testing-dependencies/) — `dependency_overrides`.
