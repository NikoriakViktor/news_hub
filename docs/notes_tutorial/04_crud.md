---
title: "CRUD на FastAPI: приклад з GET, POST, PATCH і DELETE"
description: "CRUD на FastAPI з прикладом: як змінити запис через PATCH з exclude_unset, видалити через DELETE з кодом 204 і чому null у полі ламає сервер з 500."
---

# CRUD на FastAPI: приклад з GET, POST, PATCH і DELETE { #crud }

**Коротко.** CRUD – це чотири дії з даними: створити (`POST`), прочитати (`GET`), змінити (`PATCH`) і видалити (`DELETE`). Для `PATCH` потрібна модель, у якій усі поля необов'язкові, а `model_dump(exclude_unset=True)` повертає лише те, що клієнт справді надіслав.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 4 з 24 · [← 3. POST: створюємо запис](03_writing.md) · [5. Валідація: Field і Query →](05_rules_docs.md)
> Код: [`api_08_crud`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/api_08_crud), [`client`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/client).
> Теорія: [Часткове оновлення `PATCH`](../03_fastapi_core/request_body.md#patch), [Методи HTTP](../01_http_and_rest/http_methods.md), [Коди `201` і `204`](../03_fastapi_core/responses_and_errors.md#status-codes).

> **Що ти винесеш з цього розділу.** Ти допишеш останні дві літери **CRUD**: зміну (`PATCH`) і видалення (`DELETE`). Побачиш, чому для зміни потрібна третя модель `NoteUpdate`, у якій усе необов'язкове, і що робить `model_dump(exclude_unset=True)`. Винесеш перевірку «чи є нотатка» в одну функцію `find_note`. І наживо зловиш пастку: `{"title": null}` ламає сервер з `500`.

## Де ми зараз { #where-we-are }

Після [розділу 3](03_writing.md) API вміє **C**reate (`POST /notes`) і **R**ead (`GET /notes`, `GET /notes/{note_id}`). Вхід описує `NoteCreate`, вихід — `Note`.

| Літера | Дія | Метод | Статус |
|---|---|---|---|
| **C** | створити | `POST /notes` | ✅ розділ 3 |
| **R** | прочитати | `GET /notes`, `GET /notes/{id}` | ✅ розділ 2 |
| **U** | змінити | `PATCH /notes/{id}` | цей розділ |
| **D** | видалити | `DELETE /notes/{id}` | цей розділ |

## Історія: галочка «виконано» { #story }

Користувач Тараса купив молоко й ставить галочку. Застосунок має сказати серверу: «у нотатці 1 тепер `done: true`». Більше нічого не змінилось — назва та сама.

Тарас питає Дмитра: «Мені надсилати всю нотатку — `{"title": "Купити молоко", "done": true}`? Тоді я мушу спершу її завантажити, щоб знати назву. А якщо інший телефон тим часом змінив назву — я її затру старою».

??? question "Подумай: що надсилати для зміни — усю нотатку чи лише те, що змінилось? Чи підійде для цього модель `NoteCreate`?"
    Зручніше — **лише те, що змінилось**: `{"done": true}`. Клієнту не треба знати решту полів, і він не затре чужі зміни.

    `NoteCreate` не підійде: у ній `title` **обов'язковий**. `{"done": true}` дасть `422 missing title`. А `done: bool = False` ще гірше: якщо клієнт змінює лише назву, `done` тихо стане `False`.

    Потрібна модель, де **кожне** поле необов'язкове, і спосіб відрізнити «поле не надіслали» від «надіслали значення».

    У HTTP для цього два методи: **`PUT`** — замінити ресурс цілком (надіслати все), **`PATCH`** — змінити частину (надіслати лише змінене). Дмитро обирає `PATCH`.

## Ідея: виправлення в анкеті { #idea }

Ти переїхав і хочеш змінити адресу в анкеті. Не заповнюєш нову анкету з нуля (`PUT`) — береш бланк змін і пишеш лише «адреса: ...» (`PATCH`). Порожні рядки бланка означають «не чіпати», а не «стерти».

| Анкета | FastAPI |
|---|---|
| бланк змін, усі рядки необов'язкові | `NoteUpdate`: `title: str \| None = None` |
| заповнені рядки | поля, які **прийшли** в тілі |
| «не чіпати» порожні рядки | `model_dump(exclude_unset=True)` |
| «такої анкети нема» | `404` з `find_note` |
| анкету знищено — нічого показувати | `204 No Content` |

## Крок 8. `PATCH`, `DELETE` і одна функція пошуку { #step-8 }

[`api_08_crud/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/api_08_crud/main.py) — нові частини:

```python title="api_08_crud/main.py"
class NoteUpdate(BaseModel):
    """Вхід для PATCH: усе необов'язкове — надсилаєш лише те, що міняєш."""
    title: str | None = None
    done: bool | None = None


def find_note(note_id: int) -> dict:
    """Нотатка за id або 404. Одна перевірка замість трьох однакових if."""
    log_step("функція find_note", note_id=note_id)
    if note_id not in NOTES:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int):
    """Одна нотатка за її id."""
    log_step("ендпоінт get_note", note_id=note_id)
    return find_note(note_id)


@app.patch("/notes/{note_id}", response_model=Note)
def update_note(note_id: int, changes: NoteUpdate):
    """Змінити нотатку: лише поля, які прийшли в тілі."""
    log_step("ендпоінт update_note", note_id=note_id, changes=changes)
    note = find_note(note_id)
    note.update(changes.model_dump(exclude_unset=True))   # {"done": true} → змінюється лише done
    return note


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int):
    """Видалити нотатку. 204 No Content — успіх без тіла відповіді."""
    log_step("ендпоінт delete_note", note_id=note_id)
    find_note(note_id)                   # немає → 404
    del NOTES[note_id]
```

### Три моделі — три ролі { #three-models }

| Модель | Де | `title` | `done` | `id` |
|---|---|---|---|---|
| `NoteCreate` | тіло `POST` | обов'язковий | `False`, якщо нема | — |
| `NoteUpdate` | тіло `PATCH` | `None`, якщо нема | `None`, якщо нема | — |
| `Note` | відповідь | є | є | є |

Один «предмет» — нотатка — і три моделі. Це не повтор: кожна відповідає на своє питання. Що клієнт **може надіслати** для створення? Для зміни? Що він **отримає**?

### `exclude_unset`: «не надіслали» ≠ «надіслали `None`» { #exclude-unset }

Ключовий рядок — `changes.model_dump(exclude_unset=True)`. Вивід Pydantic для трьох тіл:

```text
{'done': True}  -> title=None done=True | model_dump(): {'title': None, 'done': True} | exclude_unset: {'done': True}
{}              -> title=None done=None | model_dump(): {'title': None, 'done': None} | exclude_unset: {}
{'title': None} -> title=None done=None | model_dump(): {'title': None, 'done': None} | exclude_unset: {'title': None}
```

- `model_dump()` — **усі** поля, разом зі значеннями за замовчуванням. `note.update(...)` з ним записав би `title = None` — назва нотатки зникла б.
- `model_dump(exclude_unset=True)` — лише ті поля, які клієнт **справді надіслав**. Pydantic пам'ятає це окремо від значень.

Подивись на другий і третій рядок: об'єкти моделі **однакові** (`title=None done=None`), але `exclude_unset` їх розрізняє. Друкований об'єкт не показує, що саме прийшло, — запам'ятай це, знадобиться за хвилину.

### `find_note`: одна перевірка для трьох ендпоінтів { #find-note }

`GET`, `PATCH` і `DELETE` одної нотатки починаються однаково: «є така? нема — `404`». Три однакові `if` — три місця, де можна помилитися. Дмитро виносить перевірку у звичайну функцію `find_note`.

Тут і стає зрозуміло, чому `raise`, а не `return` ([розділ 2](02_reading.md#not-found)): `HTTPException` летить з `find_note` **крізь** ендпоінт, що її викликав, аж до FastAPI. Ендпоінту не треба перевіряти, що повернула `find_note`.

### `204 No Content` { #no-content }

Після видалення показувати нічого: нотатки вже немає. Статус **`204 No Content`** означає «успіх, тіла відповіді нема». Функція `delete_note` нічого не повертає — і правильно.

## Результат { #result }

```text
$ curl -X PATCH http://127.0.0.1:8000/notes/1 -H 'Content-Type: application/json' -d '{"done":true}'
{"id":1,"title":"Купити молоко","done":true}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/1 -H 'Content-Type: application/json' -d '{"title":"Купити 2 л молока"}'
{"id":1,"title":"Купити 2 л молока","done":true}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/99 -H 'Content-Type: application/json' -d '{"done":true}'
{"detail":"Нотатку 99 не знайдено"}
[HTTP 404]
$ curl -X DELETE http://127.0.0.1:8000/notes/1 -i
HTTP/1.1 204 No Content
date: Fri, 18 Dec 2026 08:11:28 GMT
server: uvicorn
content-type: application/json

[HTTP 204]
$ curl http://127.0.0.1:8000/notes/1
{"detail":"Нотатку 1 не знайдено"}
[HTTP 404]
$ curl -X DELETE http://127.0.0.1:8000/notes/1
{"detail":"Нотатку 1 не знайдено"}
[HTTP 404]
```

- Перший `PATCH` змінив лише `done`, `title` лишився. Другий — лише `title`, а `done: true` з першого зберігся.
- `-i` показує заголовки: `204 No Content`, після заголовків — порожньо.
- Повторний `DELETE` — `404`: видаляти вже нічого.

Консоль сервера показує, як ендпоінти викликають `find_note`:

```text
──► PATCH /notes/1   тіло: {"done": true}
    ендпоінт update_note(note_id=1, changes=NoteUpdate(title=None, done=True))
    функція find_note(note_id=1)
◄── 200 PATCH /notes/1 · 14.5 мс

──► PATCH /notes/99   тіло: {"done": true}
    ендпоінт update_note(note_id=99, changes=NoteUpdate(title=None, done=True))
    функція find_note(note_id=99)
◄── 404 PATCH /notes/99 · 1.3 мс

──► DELETE /notes/1
    ендпоінт delete_note(note_id=1)
    функція find_note(note_id=1)
◄── 204 DELETE /notes/1 · 9.4 мс
```

На `99` після `find_note` одразу йде `◄── 404`: виняток перервав і `find_note`, і `update_note`.

### Те саме з `requests` { #client }

Розділи 7–9 скрипта [`client/requests_notes.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/client/requests_notes.py):

```python
requests.patch(f"{BASE}/notes/{note_id}", json={"done": True})
requests.delete(f"{BASE}/notes/{note_id}")
r = requests.get(f"{BASE}/notes/{note_id}")
r.raise_for_status()
```

```text
=== 7. PATCH: лише одне поле
  ЗАПИТ     PATCH http://127.0.0.1:8000/notes/4
            Content-Type: application/json
            тіло: {"done": true}
  ВІДПОВІДЬ 200 OK: {"id": 4, "title": "Купити хліб", "done": true}

=== 8. DELETE: 204 без тіла, потім 404
  ЗАПИТ     DELETE http://127.0.0.1:8000/notes/4
            тіла немає
  ВІДПОВІДЬ 204 No Content: (порожнє тіло)
  ЗАПИТ     GET http://127.0.0.1:8000/notes/4
            тіла немає
  ВІДПОВІДЬ 404 Not Found: {"detail": "Нотатку 4 не знайдено"}

=== 9. Помилки — без винятків; raise_for_status() — коли треба зупинитись
  HTTPError: 404 Client Error: Not Found for url: http://127.0.0.1:8000/notes/4
```

`requests` **не кидає виняток** на `404` чи `422`: відповідь з помилкою — теж відповідь, перевіряй `r.status_code`. Якщо помилка означає «далі йти нема сенсу», виклич `r.raise_for_status()` — він кине `HTTPError` для кодів `4xx` і `5xx`. Після `204` не викликай `r.json()`: тіла нема, розбирати нічого.

## Пастка: `{"title": null}` і `500` { #pitfall-null }

Дмитро перевіряє крайні випадки:

```text
$ curl -X PATCH http://127.0.0.1:8000/notes/2 -H 'Content-Type: application/json' -d '{}'
{"id":2,"title":"Вивчити FastAPI","done":false}
[HTTP 200]
$ curl -X PATCH http://127.0.0.1:8000/notes/2 -H 'Content-Type: application/json' -d '{"title":null}'
Internal Server Error
[HTTP 500]
```

Порожнє тіло — нічого не змінилось, чесний `200`. А `{"title": null}` — **`500 Internal Server Error`**. Консоль сервера (скорочено):

```text
──► PATCH /notes/2   тіло: {"title": null}
    ендпоінт update_note(note_id=2, changes=NoteUpdate(title=None, done=None))
    функція find_note(note_id=2)
ERROR:    Exception in ASGI application
...
fastapi.exceptions.ResponseValidationError: 1 validation error:
  {'type': 'string_type', 'loc': ('response', 'title'), 'msg': 'Input should be a valid string', 'input': None}
```

??? question "Подумай: що сталося крок за кроком? Хто пропустив `null` і хто його зловив?"
    1. **Вхід** пропустив: у `NoteUpdate` `title: str | None` — `None` дозволений, бо так ми позначаємо «не надіслали».
    2. `exclude_unset=True` віддав `{'title': None}` — поле ж **надіслали**.
    3. `note.update(...)` записав у словник `title = None`. Нотатка в пам'яті тепер **зіпсована**.
    4. **Вихід** зловив: `response_model=Note` вимагає `title: str`. `None` не рядок → `ResponseValidationError` → `500`.

    Модель відповіді не дала зіпсованим даним дійти до Тараса — це її робота. Але запис у `NOTES` уже відбувся: наступний `GET /notes/2` теж дасть `500`. Ловити треба на **вході**.

`None` в `NoteUpdate` має два значення: «поле не надіслали» і «надіслали `null`». Для `exclude_unset` вони різні, для типу `str | None` — однакові. Як закрити дірку — правилами полів (`Field`) і валідаторами в [розділі 5](05_rules_docs.md); детально — [Часткове оновлення `PATCH`](../03_fastapi_core/request_body.md#patch).

??? question "Подумай: чому `500`, а не `422`? Хто винен — клієнт чи сервер?"
    `422` означає «клієнт надіслав неправильний запит» — це помилка **входу**. А тут вхід пройшов перевірку: модель `NoteUpdate` дозволила `null`. Зламався **вихід** — сервер сам зібрав неправильну відповідь. Код `5xx` означає «винен сервер», і тут це правда: модель входу недостатньо сувора.

## Повна картина CRUD { #crud-map }

```mermaid
flowchart TD
    subgraph s1["1. Запит"]
        direction LR
        req["PATCH /notes/1<br>{done: true}"]
    end
    subgraph s2["2. Вхід"]
        direction LR
        v{"NoteUpdate<br>типи вірні?"}
        e422["422"]
    end
    subgraph s3["3. Пошук"]
        direction LR
        f{"find_note(1)<br>є така?"}
        e404["404"]
    end
    subgraph s4["4. Зміна"]
        direction LR
        upd["update(exclude_unset)<br>лише done"]
    end
    subgraph s5["5. Вихід"]
        direction LR
        out{"Note<br>title — рядок?"}
        ok["200 JSON"]
        e500["500"]
    end
    s1 --> s2
    v -->|ні| e422
    v -->|так| f
    f -->|ні| e404
    f -->|так| upd
    upd --> out
    out -->|так| ok
    out -->|ні, title=null| e500
    class req,upd step;
    class v,f,out decision;
    class ok success;
    class e422,e404 warning;
    class e500 error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

| Метод і адреса | Тіло | Успіх | Помилки |
|---|---|---|---|
| `GET /notes` | — | `200`, список | `422` (параметри) |
| `GET /notes/{id}` | — | `200`, нотатка | `404`, `422` |
| `POST /notes` | `NoteCreate` | `201`, нотатка | `422` |
| `PATCH /notes/{id}` | `NoteUpdate` | `200`, нотатка | `404`, `422` |
| `DELETE /notes/{id}` | — | `204`, без тіла | `404`, `422` |

## Правило { #rule }

- Часткова зміна — `@app.patch`, модель з **усіма** полями необов'язковими, і `model_dump(exclude_unset=True)`.
- Видалення — `@app.delete(..., status_code=204)`, функція нічого не повертає.
- Повторювану перевірку «є такий ресурс?» виносимо у функцію, яка робить `raise HTTPException(404)`.
- `None` у моделі `PATCH` означає і «не надіслали», і «надіслали `null`». Без додаткових правил `null` пройде вхід і зламає дані.
- `requests` не кидає винятків на `4xx`/`5xx` — перевіряй `status_code` або виклич `raise_for_status()`.

## Як це в Django { #django }

| Що | Django (сайт) | FastAPI (API) |
|---|---|---|
| змінити | `UpdateView` / форма з `instance=note`, `POST` | `PATCH /notes/{id}` з JSON |
| які поля змінюються | усі поля форми; порожнє поле — порожнє значення | лише надіслані (`exclude_unset`) |
| знайти або 404 | `get_object_or_404(Note, pk=pk)` | своя `find_note` з `HTTPException(404)` |
| видалити | `DeleteView`: `GET` — сторінка «ви впевнені?», `POST` — видалення, редирект | `DELETE /notes/{id}` → `204` |
| відповідь після зміни | редирект на список | JSON зміненої нотатки |

У браузерних формах є лише `GET` і `POST`, тому Django-сайт видаляє через `POST`. API не прив'язаний до форм і використовує справжні методи HTTP: `PATCH`, `DELETE`. Як CRUD нотаток зроблено в Django — [ModelForm і CRUD](https://nikoriak.dev/notes_chat_app/tutorials/02_first_model/modelform_and_crud/); той самий CRUD як API на DRF — [REST API з DRF](https://nikoriak.dev/notes_chat_app/06_application_architecture/drf_rest_api_full/) у книзі Notes Chat App.

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index examples/notes_api/api_07_response_model/main.py examples/notes_api/api_08_crud/main.py
```

`1 file changed, 57 insertions(+), 20 deletions(-)`. Головне:

```diff
+class NoteUpdate(BaseModel):
+    title: str | None = None
+    done: bool | None = None
+def find_note(note_id: int) -> dict:
+    if note_id not in NOTES:
+        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
+    return NOTES[note_id]
-    if note_id not in NOTES:
-        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
-    return NOTES[note_id]
+    return find_note(note_id)
+@app.patch("/notes/{note_id}", response_model=Note)
+def update_note(note_id: int, changes: NoteUpdate):
+    note = find_note(note_id)
+    note.update(changes.model_dump(exclude_unset=True))
+    return note
+@app.delete("/notes/{note_id}", status_code=204)
+def delete_note(note_id: int):
+    find_note(note_id)
+    del NOTES[note_id]
```

Службове поле `secret` з кроку 7 прибрано: модель відповіді свою роботу показала.

## Перевір себе { #check }

??? question "1. Що буде, якщо в `update_note` написати `note.update(changes.model_dump())` без `exclude_unset`?"
    `PATCH {"done": true}` запише й `title = None`. Модель відповіді дасть `500`, а нотатка в пам'яті буде зіпсована.

??? question "2. Чому `NoteUpdate` не можна замінити на `NoteCreate`?"
    У `NoteCreate` `title` обов'язковий (`{"done": true}` → `422`), а `done` має значення за замовчуванням `False` (зміна лише назви скинула б `done`).

??? question "3. Чому повторний `DELETE /notes/1` дає `404`, а не `204`?"
    Нотатки вже нема — `find_note` кидає `404`. Деякі API в такому разі відповідають `204` («стан, якого хотів клієнт, і так досягнуто»). Обидва варіанти зустрічаються; головне — бути послідовним.

??? question "4. Клієнт надіслав `PATCH` з `{"done": "так"}`. Хто відповість і з яким кодом?"
    FastAPI, `422`, `bool_parsing`, `loc: ["body", "done"]`. Функція `update_note` не викликається.

??? question "5. Як у `requests` дізнатися, що `DELETE` вдався?"
    `r.status_code == 204`. Не викликай `r.json()` — тіла нема. Або `r.raise_for_status()`: якщо не кинув — успіх.

## Що далі { #next }

**Точка росту.** CRUD готовий. Але нотатку з порожньою назвою `""` або назвою на 10 000 символів сервер прийме. `limit=-1` — теж. А `null` у `PATCH` ламає дані. [Розділ 5. Правила і документація: `Field`, `Query`, `summary`](05_rules_docs.md).

Офіційна документація FastAPI (українською): [Тіло — оновлення](https://fastapi.tiangolo.com/uk/tutorial/body-updates/) — [часткове оновлення `PATCH`](https://fastapi.tiangolo.com/uk/tutorial/body-updates/#partial-updates-with-patch), [`exclude_unset`](https://fastapi.tiangolo.com/uk/tutorial/body-updates/#using-pydantics-exclude-unset-parameter); [Код статусу відповіді](https://fastapi.tiangolo.com/uk/tutorial/response-status-code/); [Обробка помилок](https://fastapi.tiangolo.com/uk/tutorial/handling-errors/).
