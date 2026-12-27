---
title: "FastAPI response_model, статус коди й HTTPException"
description: "Як керувати відповіддю у FastAPI: response_model ховає зайві поля, status_code ставить 201 і 204, HTTPException повертає 404, а обробник ловить свої помилки."
---

# FastAPI response_model, статус коди й HTTPException

**Коротко.** `response_model` вирішує, які поля побачить клієнт, `status_code` ставить код успіху, наприклад `201` для створення. Для помилки пиши `raise HTTPException(404, ...)`, а не `return`. Власні помилки програми перетворює на HTTP-відповідь `@app.exception_handler`.

> **Що ти винесеш з цього розділу.** Досі ми дивились, що приходить **на** сервер. Тепер — що йде **назад**: як не віддати клієнту службові поля, який код поставити на створення й видалення, як сказати «не знайдено» і як перетворити помилку предметної області («нотатку вже редагують») на зрозумілу HTTP-відповідь. Код: [`examples/fastapi_core/responses_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/responses_demo.py), версії: FastAPI 0.168.4.

## Історія: зайве поле у відповіді { #story }

У сховищі кожна нотатка має службове поле `secret`: Дмитро додав його для себе, не для клієнтів ([та сама історія в нотатках](../notes_tutorial/03_writing.md#response-model)). Ендпоінт повертає нотатку словником, як вона лежить у сховищі:

```python
@app.get("/raw/notes/{note_id}")
def get_raw(note_id: int) -> dict:
    return NOTES[note_id].model_dump()
```

```text
   GET /raw/notes/1                   → 200 {'id': 1, 'title': 'Купити молоко', 'done': False, 'secret': 'внутрішнє'}
```

??? question "Подумай: чому це проблема, якщо Тарас просто не показує `secret` у застосунку?"
    Бо відповідь бачить не лише застосунок Тараса. Будь-хто може відкрити адресу в браузері чи `curl` і прочитати все, що віддав сервер. «Клієнт не показує» — не захист. Сьогодні це внутрішня позначка, завтра — хеш пароля чи email Олени. Це пункт OWASP API3 — надмірне розкриття даних ([OWASP API Top 10](../08_security/owasp_api_top10.md)).

Правило: **сервер сам вирішує, які поля віддати**, а не покладається на клієнта.

## Крок 1. Модель відповіді { #response-model }

Опишемо, що клієнт **має** бачити, окремою моделлю. А функція хай повертає повний внутрішній об'єкт:

```python
class Note(BaseModel):             # що бачить клієнт
    id: int
    title: str
    done: bool


class NoteInternal(Note):          # що лежить у сховищі
    secret: str


@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int) -> NoteInternal:
    ...
    return NOTES[note_id]
```

```text
   GET /notes/1                       → 200 {'id': 1, 'title': 'Купити молоко', 'done': False}
```

`response_model=Note` — фільтр на виході: FastAPI пропускає результат функції через `Note`, і в JSON потрапляють лише її поля. `secret` зник.

??? question "Подумай: навіщо писати і `-> NoteInternal`, і `response_model=Note`? Чи не досить одного?"
    Вони відповідають двом різним читачам. `-> NoteInternal` — правда для Python і mypy: функція справді повертає внутрішній об'єкт, і редактор підкаже поля. `response_model=Note` — контракт для клієнта: що піде в мережу і що описано в `/docs`.

    Якщо обидва збігаються, досить анотації `-> Note`: FastAPI використає її як модель відповіді. `response_model` потрібен саме тоді, коли публічна форма **відрізняється** від того, що повертає функція. Так радить документація FastAPI.

Модель відповіді робить три речі одразу: **фільтрує** (зайве — геть), **перевіряє** (чи справді є всі обов'язкові поля) і **документує** (схема в `/docs`).

### Коли функція повернула не те { #response-validation }

Що, як функція забула поле?

```python
@app.get("/broken/notes/{note_id}", response_model=Note)
def get_broken(note_id: int) -> dict:
    return {"id": note_id, "title": "Купити молоко"}  # done забули
```

```text
   GET /broken/notes/1                → 500 'Internal Server Error'
```

А в журналі сервера:

```text
ResponseValidationError
1 validation error:
  {'type': 'missing', 'loc': ('response', 'done'), 'msg': 'Field required', 'input': {'id': 1, 'title': 'Купити молоко'}}
```

??? question "Подумай: чому тут `500`, а не `422`, як при поганому тілі запиту?"
    Бо помилився **сервер**, а не клієнт. `422` означає «твої дані не пройшли перевірку — виправ запит». Тут клієнт нічого не міг виправити: зламаний код повернув неповну відповідь. Тому `500`, а подробиці — лише в журналі сервера, не клієнту. `loc` починається з `response`, і це підказка, де шукати.

## Крок 2. Коди успіху: `201` і `204` { #status-codes }

Не кожен успіх — `200`. Створення нового ресурсу — `201 Created`, і добре сказати, де він тепер живе (заголовок `Location`). Видалення, після якого нема чого показати, — `204 No Content`, без тіла.

```python
@app.post("/notes", status_code=status.HTTP_201_CREATED, response_model=Note)
def create_note(note: NoteCreate, response: Response) -> NoteInternal:
    note_id = max(NOTES, default=0) + 1
    NOTES[note_id] = NoteInternal(id=note_id, secret="внутрішнє", **note.model_dump())
    response.headers["Location"] = f"/notes/{note_id}"
    return NOTES[note_id]


@app.delete("/notes/{note_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_note(note_id: int) -> None:
    if NOTES.pop(note_id, None) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")
```

```text
   POST /notes                        → 201 {'id': 2, 'title': 'Купити хліб', 'done': False} Location=/notes/2
   DELETE /notes/2                    → 204 ''
   DELETE /notes/2 (вдруге)           → 404 {'detail': 'Нотатку 2 не знайдено'}
```

- `status_code=` у декораторі — код **успішної** відповіді. Помилки задають інакше (крок 3).
- `status.HTTP_201_CREATED` — те саме, що `201`, але з назвою: читається легше й не дає одруківки.
- `response: Response` у параметрах — щоб додати заголовок. FastAPI сам передасть цей об'єкт і злиє заголовки з відповіддю.

Який код коли ставити і чому — [Коди відповідей HTTP: список, значення і коли який](../01_http_and_rest/status_codes.md).

## Крок 3. Помилка — це `raise`, а не `return` { #http-exception }

Тарас просить нотатку номер 7, якої немає. Перша спроба Дмитра:

```python
@app.get("/wrong/notes/{note_id}")
def get_wrong(note_id: int) -> dict:
    if note_id not in NOTES:
        return {"error": "not found"}
    ...
```

```text
   GET /wrong/notes/7                 → 200 {'error': 'not found'}
```

??? question "Подумай: що побачить код Тараса, який перевіряє лише код відповіді?"
    `200 OK` — «усе добре». Застосунок спробує показати нотатку з полем `error` замість назви. Кеші вирішать, що це звичайна сторінка, і збережуть її. Моніторинг не побачить жодної помилки. Помилка, загорнута в `200`, ховається від усіх, хто дивиться на код, а дивляться на нього майже всі.

Правильно — **кинути** `HTTPException` з кодом:

```python
@app.get("/notes/{note_id}", response_model=Note)
def get_note(note_id: int) -> NoteInternal:
    if note_id not in NOTES:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

```text
   GET /notes/7                       → 404 {'detail': 'Нотатку 7 не знайдено'}
```

Чому саме `raise`, а не `return`? Виняток перериває функцію **звідки завгодно**, навіть з глибини іншої функції чи залежності, і FastAPI перетворює його на відповідь. `return` працює лише в самому ендпоінті. Те саме `raise HTTPException(401)` у залежностях перевірки доступу — [Залежності](dependencies.md).

## Крок 4. Своя помилка предметної області { #exception-handler }

Олена почала правити нотатку на телефоні, а потім відкрила її ще й на планшеті. Щоб один пристрій не затер правки іншого, у коді є правило: нотатку, яку вже редагують, не можна відкрити для редагування вдруге. Функція `start_editing` нічого не знає про HTTP, і так має бути: її викликають і з API, і з нічного скрипта, який прибирає старі нотатки.

```python
class NoteLocked(Exception):
    def __init__(self, note_id: int, until: str) -> None:
        self.note_id, self.until = note_id, until


def start_editing(note_id: int) -> None:         # «глибоко в коді»: про HTTP не знає
    raise NoteLocked(note_id, until="18:05")
```

Для простоти тут `start_editing` завжди знаходить нотатку зайнятою: нас цікавить, що станеться з винятком.

??? question "Подумай: якщо `start_editing` кине `NoteLocked`, а ендпоінт його не зловить, що отримає Тарас?"
    `500 Internal Server Error`: FastAPI не знає, що це за виняток, тож вважає його збоєм сервера. А насправді це звичайна ситуація з чітким значенням — «конфлікт, спробуй пізніше». Її треба перекласти на мову HTTP.

Перекладач — **обробник винятку**. Його реєструють один раз для всього застосунку:

```python
@app.exception_handler(NoteLocked)
async def note_locked_handler(request: Request, exc: NoteLocked) -> JSONResponse:
    return JSONResponse(status_code=status.HTTP_409_CONFLICT,
                        content={"detail": f"нотатку {exc.note_id} редагують на іншому пристрої до {exc.until}"},
                        headers={"Retry-After": "300"})


@app.post("/notes/{note_id}/edit")
def edit_note(note_id: int) -> dict:
    start_editing(note_id)
    return {"ok": True}
```

```text
   POST /notes/1/edit                 → 409 {'detail': 'нотатку 1 редагують на іншому пристрої до 18:05'} Retry-After=300
```

Ендпоінт `edit_note` не містить жодного `try`. Код предметної області кидає свій виняток, обробник один раз перекладає його в `409`, і так — у кожному ендпоінті, де може статися ця ситуація.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;

    subgraph T1 ["1 · ендпоінт"]
        direction LR
        a1["POST /notes/1/edit"] --> a2["edit_note(1)"]
    end
    subgraph T2 ["2 · код предметної області"]
        direction LR
        b1["start_editing(1)"] --> b2["raise NoteLocked"]
    end
    subgraph T3 ["3 · FastAPI шукає обробник"]
        direction LR
        c1{"є exception_handler<br>для NoteLocked?"} -->|так| c2["note_locked_handler"]
        c1 -->|ні| c3["500"]
    end
    subgraph T4 ["4 · відповідь"]
        direction LR
        d1["409 + detail<br>+ Retry-After"]
    end
    T1 --> T2 --> T3 --> T4

    class a1,a2,b1 step
    class b2 error
    class c1 decision
    class c2,d1 success
    class c3 error
```

Один формат помилки на весь API (з полями `type`, `title`, `status`, `detail`) — стандарт RFC 9457, і обробники — саме те місце, де його запроваджують: [Формат помилок](../01_http_and_rest/errors.md).

## Що бачить документація { #openapi }

```text
   POST /notes responses: ['201', '422']
   схема 201: {'$ref': '#/components/schemas/Note'}
```

FastAPI сам описав `201` з моделлю `Note` і `422` для поганого тіла. А `404` і `409` в описі немає: FastAPI не може здогадатися, які `raise` є в коді. Їх додають параметром `responses=` — це наступна тема: [OpenAPI](openapi.md).

## Далі, у новинах { #news-hub }

У новинному агрегаторі ті самі чотири прийоми працюють на справжніх випадках: дублікат новини, збій мовної моделі. Схема показує шлях запиту саме там; `422` і `404` на ній — ті самі, що й у нотатках.

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

| Прийом | Де |
|---|---|
| `response_model=list[NewsItem]`, `ScrapeReport`, `Stats` | [крок 2](../tutorials/02_typing_pydantic/newsitem_in_api.md#docs); у [кроці 1](../tutorials/01_fastapi_basics/pains.md#docs) — `list[dict]` і що з цього виходить |
| вхід `NewsCreate`, вихід `NewsOut` (з `id`) | [крок 3](../tutorials/03_sqlalchemy_alembic/crud.md) |
| `HTTPException(404)` і `409` для дубліката `url` | `GET /api/news/{news_id}`, `POST /api/news` ([крок 3](../tutorials/03_sqlalchemy_alembic/crud.md)) |
| `status_code=201`, `204` | створення й видалення новини (крок 3) |
| `@app.exception_handler(LLMError)` | помилка мовної моделі → `502`, відкритий circuit breaker → `503` з `Retry-After` ([крок 7](../tutorials/07_llm_api/endpoints_and_tests.md)) |

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| одна модель на вхід і вихід з полями на кшталт `password` | секрет повертається клієнту | окремі `XxxIn` і `XxxOut`, `response_model` |
| `return {"error": "not found"}` | клієнт отримує `200` | `raise HTTPException(404, ...)` |
| `HTTPException` у коді предметної області | бізнес-логіка залежить від HTTP, її не викликаєш зі скрипта | свій виняток + `exception_handler` |
| `status_code=201` для помилки | `status_code` у декораторі — лише для успіху | `raise HTTPException(...)` |
| тіло у відповіді `204` | порушення HTTP; клієнти можуть зламатися | `-> None`, нічого не повертати |
| деталі винятку в `detail` для `500` | клієнт бачить внутрішню будову | загальне повідомлення; подробиці — в журнал |

## Налагодження { #debugging }

- `500` і `ResponseValidationError` у журналі — функція повернула не ту форму. `loc` починається з `response`: дивись, якого поля бракує.
- Поле не з'являється у відповіді — його немає в моделі відповіді. Модель відповіді фільтрує мовчки.
- `/openapi.json` → `paths` → `responses` показує, які коди FastAPI знає для ендпоінта.

## Безпека { #security }

- **Модель відповіді — це фільтр.** Не повертай ORM-об'єкти й внутрішні словники без неї.
- **`500` не розповідає подробиць.** Текст винятку й трасування — лише в журнал сервера.
- **`404` чи `403`?** Якщо сам факт існування ресурсу — секрет (чужа нотатка), відповідай `404` і тоді, коли ресурс є, але доступу немає. Докладно — [Авторизація](../08_security/authorization.md).

## Перевір себе { #questions }

1. Що робить `response_model`, якщо функція повертає об'єкт з зайвими полями? А якщо поля бракує?
2. Коли потрібен `response_model`, а коли досить анотації `-> Model`?
3. Чому помилку «не знайдено» кидають `raise HTTPException`, а не повертають `return`?
4. Чим `422` відрізняється від `500` з `ResponseValidationError`?
5. Навіщо свій виняток і `exception_handler`, якщо можна кинути `HTTPException(409)` прямо в `start_editing`?

??? success "Відповіді"

    1. Зайві поля відкидає. Якщо поля бракує — `500` і `ResponseValidationError` у журналі.
    2. `response_model` — коли публічна форма відрізняється від того, що повертає функція. Якщо однакові — досить `-> Model`.
    3. `return` дав би `200` з помилкою в тілі. `raise` перериває виконання звідки завгодно, і FastAPI перетворює виняток на відповідь з потрібним кодом.
    4. `422` — помилка клієнта: його дані не пройшли перевірку. `500` — помилка сервера: код повернув неповну відповідь.
    5. Щоб код предметної області не залежав від HTTP: його можна викликати зі скрипта чи тесту, а переклад у `409` живе в одному місці.

## Що далі { #next }

[Документація FastAPI: Swagger /docs і OpenAPI](openapi.md) — як усе, що ти оголосив (параметри, тіло, відповіді), стає документацією `/docs`, і як дописати те, чого FastAPI сам не бачить.

**Джерела:** FastAPI — [Response Model](https://fastapi.tiangolo.com/tutorial/response-model/), [Extra Models](https://fastapi.tiangolo.com/tutorial/extra-models/), [Response Status Code](https://fastapi.tiangolo.com/tutorial/response-status-code/), [Handling Errors](https://fastapi.tiangolo.com/tutorial/handling-errors/), [Response — Change Headers](https://fastapi.tiangolo.com/advanced/response-headers/).
