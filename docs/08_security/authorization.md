---
title: "Авторизація у FastAPI: ролі, scopes і права на запис"
description: "Чим авторизація відрізняється від автентифікації і як зробити її у FastAPI: ролі, scopes, перевірка власника запису, вразливість IDOR (BOLA) і зайві поля."
---

# Авторизація у FastAPI: ролі, scopes і права на запис

**Коротко.** Автентифікація каже, хто надіслав запит, а авторизація – що йому можна. У FastAPI перевіряй три речі: чи дозволено цей ендпоінт (роль у `Depends`), чи належить користувачу цей запис (умова `owner_id` у запиті до бази) і які поля можна змінити (окрема модель для входу).

> **Що ти винесеш з цього розділу.** Ти вже знаєш, як сервер дізнається, **хто** надіслав запит ([Автентифікація](authentication.md)). Тепер — друге питання: **що цій людині можна**. Спершу ти побачиш його на чистому Python, на словнику з трьох нотаток, і зрозумієш, чому правило «лише своє» так легко забути. Потім розберемо три рівні авторизації в FastAPI, від простого до складного: чи можна цей **ендпоінт**, чи можна цей **запис**, які **поля** можна задати й побачити. Наостанок — scopes (дозволи в токені, розділ «Advanced» документації FastAPI) і застосунок з двома входами: API і Telegram-бот з одними правилами. Код: [`examples/security/authz_plain.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_plain.py), [`authz_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_app.py), [`authz_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_demo.py); версії: FastAPI 0.168.1, PyJWT 2.15.

## Історія: Тарас читає чужу нотатку { #story }

Дмитро пише бекенд застосунку нотаток. У ньому двоє користувачів: **Олена** і **Тарас**. Обидва вміють входити: сервер видає токен, а кожен запит з токеном сервер упізнає. Олена записала собі нотатку номер `2` — «Подарунок Тарасу». Це сюрприз.

Тарас бачить у застосунку свою нотатку: адреса `GET /notes/3`. Він звик перевіряти друга на міцність і пробує `GET /notes/2`. Сервер відповідає `200` — і показує «Подарунок Тарасу».

??? question "Подумай: токен у Тараса справжній, сервер його перевірив. Що тоді пішло не так?"
    Сервер відповів на питання «**хто** ти?» — «Тарас, токен правильний». Але не поставив друге питання: «чи **можна** Тарасу саме цю нотатку?». Перше питання — **автентифікація**, друге — **авторизація**. Перевірки токена недостатньо: вона пускає в застосунок, а не до кожного запису в ньому.

## Спершу — простий Python { #plain-python }

Без FastAPI і без токенів. Користувач — просто рядок з іменем, нотатки — словник. Функція `get_note_naive` повертає нотатку за номером і перевіряє лише, що така є:

```python title="authz_plain.py (фрагмент)"
NOTES = {
    1: {"owner": "olena", "title": "Пароль від Wi-Fi"},
    2: {"owner": "olena", "title": "Подарунок Тарасу"},
    3: {"owner": "taras", "title": "Список Тараса"},
}


def get_note_naive(user: str, note_id: int) -> tuple[int, object]:
    """Перевіряє лише, що запис є. Хто питає — не важливо."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    return 200, note["title"]


def get_note_checked(user: str, note_id: int) -> tuple[int, object]:
    """Та сама функція з правилом «лише свою»."""
    note = NOTES.get(note_id)
    if note is None or note["owner"] != user:
        return 404, "нотатки немає"                    # чужа = її немає
    return 200, note["title"]
```

```text
--- 1. без перевірки власника
   olena  get_note_naive(  2)   -> (200, 'Подарунок Тарасу')
   taras  get_note_naive(  2)   -> (200, 'Подарунок Тарасу')
   taras  get_note_naive(999)   -> (404, 'нотатки немає')
--- 2. з перевіркою власника
   olena  get_note_checked(  2) -> (200, 'Подарунок Тарасу')
   taras  get_note_checked(  2) -> (404, 'нотатки немає')
   taras  get_note_checked(999) -> (404, 'нотатки немає')
```

Параметр `user` у `get_note_naive` є, але функція ним не користується. Саме так виглядає вразливість з історії: «хто питає» відомо, а перевірки немає. Друга версія додає одну умову, `note["owner"] != user`, і Тарас отримує те саме, що й для неіснуючої нотатки.

Тепер Дмитро додає другу функцію — перейменувати нотатку:

```python title="authz_plain.py (фрагмент)"
def rename_note(user: str, note_id: int, title: str) -> tuple[int, object]:
    """Друга функція. Правило власника треба написати ще раз — і його забули."""
    note = NOTES.get(note_id)
    if note is None:
        return 404, "нотатки немає"
    note["title"] = title
    return 200, note["title"]
```

```text
--- 3. друга функція, правило забули
   taras  rename_note(2, 'Зламано') -> (200, 'Зламано')
   olena  get_note_checked(2)       -> (200, 'Зламано')
```

??? question "Подумай: читання вже захищене. Що болить у такому підході, коли функцій стане двадцять?"
    Три речі.

    1. **Правило повторюється в кожній функції.** Читання, перейменування, видалення, список — і в кожній свій `if owner != user`. Третій рядок виводу показує, що буде, коли в одній його забули: Тарас перейменував нотатку Олени, хоча прочитати її не може.
    2. **Забуту перевірку нічого не підказує.** Код працює, тести «Олена читає свою нотатку» зелені. Помилку видно лише тоді, коли хтось навмисно спробує чужий номер.
    3. **Який код повернути — теж рішення.** `get_note_checked` для чужої нотатки повертає `404`, як для неіснуючої. Чому не `403 Forbidden` («заборонено»)? Бо `403` підтвердив би: нотатка номер `2` існує, просто не твоя. Детально — у розділі [BOLA](#bola).

    FastAPI допоможе з першими двома: правило можна винести в **залежність**, яка повертає вже перевірений об'єкт, — і ендпоінт без неї просто не отримає нотатки.

## Проблема { #problem }

Повернемось до справжнього API. Тарас увійшов, токен справжній. `GET /api/notes/2` повертає нотатку Олени — бо ендпоінт перевірив, **що** запит від когось, хто увійшов, але не перевірив, **чия** це нотатка.

Це найчастіша вразливість API. У списку OWASP API Security Top 10 2023 (OWASP — відкрита спільнота з безпеки, яка веде списки найпоширеніших вразливостей) вона стоїть першою, API1:2023: автентифікація є, авторизації немає.

Чому її так важко помітити:

- її **не видно в `/docs`**: ендпоінт виглядає захищеним, бо вимагає токен;
- її **не ловлять тести** «без токена → `401`»: з токеном усе працює;
- вона **з'являється знову** щоразу, коли додають новий ендпоінт, нову версію API або новий вхід у застосунок. Наприклад, Telegram-бот робить те саме, що API, але правило «хто може змінювати» в ньому забули.

## Ментальна модель { #mental-model }

Побутова аналогія. Пропуск у бізнес-центр перевіряє охоронець на вході: «ти працюєш тут?» — це **автентифікація**. Але з пропуском ти не відчиниш будь-який кабінет: ключ від кабінету `214` є лише в тих, хто там працює, — це **авторизація**. А в кабінеті може бути шафа з документами, яку відкриває лише бухгалтер.

Автентифікація відповідає «хто ти», авторизація — «що тобі можна». Друга має три рівні, і кожен перевіряється окремо:

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    R["запит<br>PATCH /notes/1"] --> A{"хто ти?<br>токен"}
    A -- "невідомо" --> E401["401"]
    A -- "Тарас" --> F{"функція:<br>можна PATCH?"}
    F -- "ні" --> E403a["403<br>(BFLA)"]
    F -- "так" --> O{"об'єкт:<br>можна цю нотатку?"}
    O -- "не бачить" --> E404["404<br>(BOLA)"]
    O -- "бачить, не змінює" --> E403b["403"]
    O -- "так" --> P{"поля:<br>які можна задати?"}
    P -- "owner_id" --> E422["422<br>(BOPLA)"]
    P -- "title" --> OK["200"]

    class R step
    class A,F,O,P decision
    class E401,E403a,E404,E403b,E422 error
    class OK success
```

Три скорочення з діаграми — назви пунктів OWASP. Розшифруємо їх одразу:

- **BFLA** (Broken Function Level Authorization) — зламана авторизація на рівні **функції**: звичайний користувач викликає адмінський ендпоінт. Як у бізнес-центрі: пропуск відчинив серверну.
- **BOLA** (Broken Object Level Authorization) — на рівні **об'єкта**: користувач отримує чужий запис за його номером. Ключ від твого кабінету підійшов до сусіднього.
- **BOPLA** (Broken Object Property Level Authorization) — на рівні **властивості** (поля): користувач задає або бачить поле, якого не мав би. У свій кабінет ти зайшов законно, але переписав табличку з іменем власника на дверях.

| Рівень | Питання | OWASP API Top 10 2023 | У FastAPI |
|---|---|---|---|
| функція | чи можна цей **ендпоінт** (адмінський, запис)? | API5 Broken Function Level Authorization | `Security(..., scopes=[...])`, `dependencies=[...]` на маршруті чи роутері |
| об'єкт | чи можна **цей запис** (чужа нотатка за id)? | API1 Broken Object Level Authorization | фільтр за власником у запиті до бази, залежність, що повертає дозволений об'єкт |
| властивість | які **поля** можна задати й побачити? | API3 Broken Object Property Level Authorization | окремі моделі запиту й відповіді, `extra="forbid"`, `response_model` |

Перший рівень видно з маршруту. Другий і третій — лише з даних, тому їх і забувають.

??? question "Подумай: на діаграмі `401` і `403` — дві різні відмови. Чим вони відрізняються для клієнта?"
    `401 Unauthorized` означає «я не знаю, хто ти»: токена немає або він недійсний. Клієнт може увійти ще раз і повторити. `403 Forbidden` означає «я знаю, хто ти, і тобі не можна». Повторний вхід нічого не змінить. Назва `401` історично невдала — по суті це «unauthenticated». Різниця між кодами — у [Кодах відповідей](../01_http_and_rest/status_codes.md).

### Приклад цієї сторінки { #example }

Усі кроки нижче працюють на одному застосунку [`authz_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_app.py). У ньому три користувачі (Олена, Тарас і адмін), три нотатки й група `10`, у якій Олена й Тарас разом. Кожна вразливість показана поруч зі своїм виправленням: `/v1` — як буває, `/v2` — як треба. Скрипт [`authz_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/authz_demo.py) надсилає запити через `TestClient`, без мережі.

Хто такий користувач, у застосунку вирішує одна залежність `current_user`: вона читає токен з заголовка `Authorization: Bearer …`, перевіряє його й повертає `User`. Як це влаштовано, ти бачив на сторінці [Автентифікація](authentication.md). Тут нам досить псевдоніма:

```python title="authz_app.py (фрагмент)"
Anyone = Annotated[User, Depends(current_user)]      # будь-хто, хто увійшов
```

## Крок 1. Перевірка функції: BFLA { #bfla }

Найпростіший рівень. У застосунку є адмінська дія — видалити користувача. Дмитро думав так: «маршрут прихований, у `/docs` його не видно, звичайний користувач про нього не знає».

```python title="authz_app.py (фрагмент)"
@app.delete("/v1/users/{user_id}", include_in_schema=False)            # «його ж не видно в /docs»
def delete_user_v1(user_id: int, user: Anyone) -> dict[str, int]:
    ...

@app.delete("/v2/users/{user_id}")
def delete_user_v2(user_id: int, user: Annotated[User, Security(current_user, scopes=["users:delete"])]):
    ...
```

`/v1` вимагає лише вхід (`Anyone`). `/v2` вимагає ще й дозвіл `users:delete`. Поки що читай `Security(current_user, scopes=["users:delete"])` як «той самий `current_user`, але вимагай у токені дозвіл `users:delete`». Що таке дозволи (scopes) і як вони працюють — у [кроці 4](#scopes).

??? question "Подумай: Тарас — звичайний користувач. Що він отримає на `DELETE /v1/users/1`, якщо маршруту немає в `/docs`?"
    `200`. `include_in_schema=False` прибирає маршрут лише з документації, а не з застосунку:

    ```text
    --- 6. API5 BFLA: адмін-функція звичайному користувачу
       /v1/users/{id} в OpenAPI: False
       Тарас DELETE /v1/users/1                 → 200 {'deleted': 1}
       Тарас DELETE /v2/users/1                 → 403 {'detail': 'бракує scope: users:delete'}
       адмін DELETE /v2/users/2                 → 200 {'deleted': 2}
    ```

- **Прихований маршрут — не захищений.** `include_in_schema=False` ховає його з `/docs`, але не з мережі. Адмінські шляхи вгадують за шаблоном (`/admin/...`, `DELETE` замість `GET`, `/v1/` поруч з `/v2/`).
- **Права на рівні роутера**, а не кожного маршруту: `APIRouter(prefix="/admin", dependencies=[Security(current_user, scopes=["admin"])])` — новий маршрут у роутері захищений сам. Залежності в `dependencies=[...]` виконуються для кожного маршруту, але нічого не передають у функцію: їм досить кинути `401` чи `403`. Про цей прийом — [Залежності](../03_fastapi_core/dependencies.md).
- **Тест, що нічого не забуто**: обійти всі маршрути застосунку і порівняти з явним списком публічних — так зроблено в News Hub ([Тести безпеки API на Python: атаки як тести pytest](../tutorials/08_security/security_tests.md#public)) і в [інвентарі OWASP API9](owasp_api_top10.md#api9).

Найпростіша форма перевірки функції — роль: «адмін чи ні». Так зроблено в News Hub: одна залежність `require_admin` і `dependencies=[AdminDep]` на адмінських операціях ([нижче](#news-hub)).

## Крок 2. Перевірка об'єкта: BOLA { #bola }

Тепер — історія з початку сторінки, вже у FastAPI. `/v1` повторює `get_note_naive` з простого Python: є користувач `user`, але його ніхто не питає. `/v2` виносить правило в залежність `readable_note`:

```python title="authz_app.py (фрагмент)"
@app.get("/v1/notes/{note_id}", response_model=NoteOut)
def get_note_v1(note_id: int, user: Reader) -> Note:
    return note_or_404(note_id)                                         # автентифікація є, авторизації немає


def readable_note(note_id: int, user: Reader) -> Note:
    note = notes.get(note_id)
    if note is None or not can_read(user, note, groups[user.id]):
        raise HTTPException(404, detail="нотатки немає")               # чужа = її немає
    return note


@app.get("/v2/notes/{note_id}", response_model=NoteOut)
def get_note_v2(note: Annotated[Note, Depends(readable_note)]) -> Note:
    return note
```

`Reader` — той самий користувач, що й `Anyone`, з дозволом на читання (його розберемо в [кроці 4](#scopes)). `can_read` — правило «хто бачить нотатку»: автор, учасник групи нотатки або будь-хто, якщо нотатка публічна:

```python title="authz_app.py (фрагмент)"
def can_read(user: User, note: Note, user_groups: frozenset[int]) -> bool:
    return note.owner_id == user.id or bool(note.group_ids & user_groups) or note.is_public
```

??? question "Подумай: нотатка `2` — особиста нотатка Олени, `1` — нотатка групи `10`, `999` — немає зовсім. Що отримає Тарас від `/v1` і `/v2`?"
    ```text
    --- 1. API1 BOLA: чужа нотатка за id
       Тарас GET /v1/notes/2 (особиста Олени)   → 200 {'id': 2, 'title': 'Подарунок Тарасу'}
       Тарас GET /v2/notes/2 (особиста Олени)   → 404 {'detail': 'нотатки немає'}
       Тарас GET /v2/notes/1 (нотатка групи)    → 200 {'id': 1, 'title': 'Пароль від Wi-Fi'}
       Тарас GET /v2/notes/999 (немає)          → 404 {'detail': 'нотатки немає'}
    ```

    `/v1` віддав сюрприз. `/v2` для чужої і для неіснуючої нотатки відповідає однаково, а нотатку групи показує: Тарас у групі `10`.

- **Залежність повертає вже дозволений об'єкт.** Ендпоінт не може «забути» перевірку: без `readable_note` він нотатки взагалі не отримає. Той самий прийом, що `get_news_or_404` у News Hub, тільки з умовою доступу. Це й лікує першу біль простого Python: правило написане один раз, а кожен ендпоінт просить готову нотатку.
- **Чужа нотатка — `404`, як неіснуюча.** `403` підтвердив би, що нотатка з id `2` існує, — уже витік: перебором id видно, скільки записів і які номери зайняті.
- **У справжній базі перевірка — у запиті**, а не після нього: `select(NoteRow).where(NoteRow.id == note_id, NoteRow.owner_id == user.id)`. Список так само: `GET /notes` фільтрує за власником у SQL, а не «завантажити все й відкинути чуже».
- **UUID замість `int` не лікує BOLA.** Важче вгадати, але id потрапляють у посилання, журнали, листи. Перевірка доступу потрібна однаково.

### Бачить, але не змінює { #read-vs-write }

Коли запис бачать кілька людей (нотатка групи), правило розпадається на два: хто **бачить** і хто **змінює**. Пригадай `rename_note` з простого Python: читання було захищене, а зміна — ні. Тому правило зміни — окрема функція:

| Хто | Бачить | Змінює й видаляє |
|---|---|---|
| автор | так | так |
| учасник групи нотатки | так | ні — `403` |
| інший користувач | ні — `404` | ні — `404` |

```python title="authz_app.py (фрагмент)"
def can_edit(user: User, note: Note) -> bool:
    """ОДНЕ правило для всіх входів: змінює автор або адмін. Учасник групи — лише читає."""
    return note.owner_id == user.id or user.role == "admin"
```

`PATCH /v2/notes/{note_id}` спершу бере нотатку через `readable_note`, потім питає `can_edit`:

```python title="authz_app.py (фрагмент)"
@app.patch("/v2/notes/{note_id}", response_model=NoteOut)
def patch_note_v2(body: NoteUpdate, user: Writer, note: Annotated[Note, Depends(readable_note)]) -> Note:
    if not can_edit(user, note):
        raise HTTPException(403, detail="змінювати може лише автор")   # бачить, тож 403 чесний
    note.title = body.title
    return note
```

??? question "Подумай: щойно ми казали «чуже — `404`». Чому тоді Тарасу на `PATCH /v2/notes/1` — `403`?"
    Бо нотатку `1` (групи) Тарас і так бачить: `GET /v2/notes/1` віддав її з `200`. Приховувати нічого, тож `403` чесний і корисніший — клієнт знає, що справа в правах, а не в номері.

    ```text
    --- 3. учасник групи бачить, але не змінює
       Тарас PATCH /v2/notes/1                  → 403 {'detail': 'змінювати може лише автор'}
       Олена PATCH /v2/notes/1                  → 200 {'id': 1, 'title': 'Wi-Fi (новий)'}
    ```

    Для стороннього — `404`, бо `readable_note` спрацьовує раніше за `can_edit`.

### Покроково: `PATCH /v2/notes/1` від Тараса { #trace }

Ось що відбувається з цим запитом усередині FastAPI, крок за кроком. Спершу виконуються залежності (користувач, тіло, нотатка), а вже потім — тіло функції ендпоінта:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. current_user: scopes notes:write + notes:read"]
        direction LR
        a1["токен Тараса<br>scope: notes:read notes:write"] --> a2{"усі потрібні<br>scopes є?"}
        a2 -- "так" --> a3["user = taras"]
    end
    subgraph S2 ["2. NoteUpdate: тіло"]
        direction LR
        b1["title: Зламано"] --> b2{"зайві поля?<br>extra=forbid"}
        b2 -- "ні" --> b3["body.title"]
    end
    subgraph S3 ["3. readable_note: об'єкт"]
        direction LR
        c1{"нотатка 1 є і<br>can_read(taras)?"} -- "так, група 10" --> c2["note 1"]
    end
    subgraph S4 ["4. can_edit: дія"]
        direction LR
        d1{"owner_id = taras<br>або admin?"} -- "ні, owner = olena" --> d2["403 змінювати<br>може лише автор"]
    end
    S1 --> S2 --> S3 --> S4

    class a1,b1 step
    class a2,b2,c1,d1 decision
    class a3,b3,c2 success
    class d2 error
```

## Крок 3. Перевірка властивостей: BOPLA { #bopla }

Об'єкт свій, ендпоінт дозволений — а проблема все одно можлива. Два боки одного ризику: клієнт **задає** поле, якого не мав би (масове присвоєння, mass assignment), або **бачить** поле, якого не мав би (надмірні дані у відповіді).

`/v1` для `PATCH` перевіряє власника чесно, але тіло запиту бере як словник і копіює в нотатку **кожне** поле:

```python title="authz_app.py (фрагмент)"
@app.patch("/v1/notes/{note_id}", response_model=NoteOut)
async def patch_note_v1(note_id: int, request: Request, user: Writer) -> Note:
    note = note_or_404(note_id)
    if note.owner_id != user.id:
        raise HTTPException(403, detail="не твоя нотатка")
    for key, value in (await request.json()).items():                   # будь-яке поле з тіла
        setattr(note, key, value)
    return note
```

`/v2` приймає тіло моделлю з одним полем і забороняє зайві:

```python title="authz_app.py (фрагмент)"
class NoteUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
```

??? question "Подумай: Тарас надсилає у свою нотатку `3` тіло `{"title": "x", "owner_id": 1}`. Що станеться в `/v1` і в `/v2`?"
    ```text
    --- 4. API3 масове присвоєння: owner_id у тілі
       Тарас PATCH /v1/notes/3 + owner_id=1     → 200 {'id': 3, 'title': 'x'}
       власник нотатки 3 тепер: 1 | Тарас її більше не змінить: 403
       Тарас PATCH /v2/notes/3 + owner_id=1     → 422 extra_forbidden ['body', 'owner_id']
    ```

    `/v1` мовчки переписав власника: нотатка тепер Оленина, і Тарас її більше не змінить. Так само можна було б «підкинути» нотатку з образливою назвою чужій людині. `/v2` відповів `422` з точним місцем: зайве поле `owner_id` у тілі.

Другий бік — що сервер **віддає**. `/v1` повертає користувача цілком, `/v2` — через модель відповіді `UserOut` з двома полями:

```python title="authz_app.py (фрагмент)"
@app.get("/v1/users/me")
def me_v1(user: Anyone) -> dict[str, Any]:
    return user.__dict__


@app.get("/v2/users/me", response_model=UserOut)
def me_v2(user: Anyone) -> User:
    return user
```

```text
--- 5. API3 надмірні дані у відповіді
   GET /v1/users/me                         → 200 {'id': 2, 'name': 'taras', 'role': 'user', 'password_hash': '$argon2id$…taras', 'telegram_id': 1002}
   GET /v2/users/me                         → 200 {'id': 2, 'name': 'taras'}
```

- **`/v1` перевірив власника — і все одно вразливий.** `setattr` для кожного поля з `request.json()` дав змінити `owner_id`. Відповідь навіть не показала зміни: `NoteOut` фільтрує поля. Так масове присвоєння часто й лишається непоміченим.
- **Модель запиту — білий список полів**; `extra="forbid"` робить спробу видимою (`422`). Розбір — [Масове присвоєння](../02_typing_and_pydantic/config_dict.md#mass-assignment).
- **Модель відповіді — білий список того, що бачить клієнт.** `return user.__dict__` віддав хеш пароля й прив'язку до Telegram. `response_model=UserOut` лишив два поля. Фільтрувати на клієнті («фронтенд же не показує») — не захист: відповідь видно в DevTools. Як працює `response_model` — [Відповідь і помилки](../03_fastapi_core/responses_and_errors.md#response-model).
- **Одна модель на запит і відповідь** (`User` і туди, і назад) — шлях до обох помилок одразу.

## Крок 4. Ролі й scopes { #scopes }

Досі «можна чи ні» вирішували два способи: роль користувача (`user.role == "admin"`) і псевдоніми `Reader`, `Writer`. Тепер подивимось, що за ними стоїть. Це вже розділ **Advanced** документації FastAPI — OAuth2 scopes.

**Роль** описує людину («адмін», «користувач»). **Scope** (дослівно «обсяг», тут — дозвіл) — це рядок у токені, який каже, що **цьому токену** можна: «читати нотатки», «видаляти користувачів». Сервер при вході перетворює роль на набір scopes, а ендпоінт перевіряє scope, а не роль. Так можна видати тому самому користувачу токен з меншими правами — наприклад, скрипту, що лише читає.

Аналогія з бізнес-центром: роль — твоя посада, scope — набір ключів, які ти взяв сьогодні. Кур'єру, що забирає пошту, ти даси ключ від поштової скриньки, а не від кабінету, хоча сам маєш обидва.

```python title="authz_app.py (фрагмент)"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token", scopes=SCOPES)


def current_user(security_scopes: SecurityScopes, token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    authenticate = f'Bearer scope="{security_scopes.scope_str}"' if security_scopes.scopes else "Bearer"
    ...                                                       # decode → user, як на сторінці «Автентифікація»
    granted = set(claims.get("scope", "").split())
    missing = [s for s in security_scopes.scopes if s not in granted]
    if missing:
        raise HTTPException(403, detail=f"бракує scope: {' '.join(missing)}",
                            headers={"WWW-Authenticate": authenticate})
    return user


Reader = Annotated[User, Security(current_user, scopes=["notes:read"])]
Writer = Annotated[User, Security(current_user, scopes=["notes:write"])]
```

Нові слова в цьому коді:

- **`SCOPES`** — словник «назва дозволу → опис», наприклад `"notes:read": "читати свої нотатки"`. `OAuth2PasswordBearer(..., scopes=SCOPES)` описує ці дозволи в OpenAPI.
- **`SecurityScopes`** — спеціальний параметр залежності. FastAPI сам кладе в нього список scopes, яких вимагають ендпоінт і всі залежності над ним. `security_scopes.scopes` — список, `security_scopes.scope_str` — ті самі назви через пробіл.
- **`scope` у токені** — рядок через пробіл (`"notes:read notes:write"`), так вимагає OAuth2. Тому `claims.get("scope", "").split()`.

- **`Security(dep, scopes=[...])`** — це `Depends`, який ще й передає список потрібних scopes у параметр `SecurityScopes` залежності. Scopes **накопичуються** вздовж дерева залежностей: `PATCH /v2/notes/{id}` бере `Writer` і `readable_note` (з `Reader`), тож вимагає обидва.
- **Ці scopes з'являються в OpenAPI** — у `/docs` видно, що потрібно кожній операції.
- **`401` чи `403`.** Немає токена або він недійсний — `401`. Токен справжній, але scope бракує — `403`, з `WWW-Authenticate: Bearer scope="..."` (RFC 6750 радить для цього `error="insufficient_scope"`).

??? question "Подумай: у Тараса токен лише з `notes:read`. Що він отримає на `PATCH` своєї нотатки `3` і на `GET` тієї самої нотатки?"
    ```text
    --- 2. scopes: токен лише на читання
       PATCH з notes:read                       → 403 {'detail': 'бракує scope: notes:write'} | WWW-Authenticate: Bearer scope="notes:write"
       GET з notes:read                         → 200 {'id': 3, 'title': 'Список Тараса'}
       OpenAPI scopes: {'notes:read': 'читати свої нотатки', 'notes:write': 'змінювати свої нотатки', 'users:delete': 'видаляти користувачів (адмін)'}
       PATCH /v2/notes/{note_id} security: [{'OAuth2PasswordBearer': ['notes:write', 'notes:read']}]
    ```

    Нотатка своя, але токен — «лише читати»: `403`. Останній рядок показує накопичення: `PATCH` вимагає і `notes:write` (від `Writer`), і `notes:read` (від `readable_note`), хоча в коді ендпоінта `notes:read` не написано.

### Scopes просить клієнт, дає сервер { #grant-scopes }

У формі входу OAuth2 є поле `scope` — клієнт **просить** дозволи. Документація FastAPI у прикладі кладе `form_data.scopes` у токен як є і окремо попереджає, що в реальному застосунку так не можна. Якщо скопіювати приклад без цього попередження:

```python title="authz_app.py (фрагмент)"
ROLE_SCOPES = {"user": {"notes:read", "notes:write"}, "admin": set(SCOPES)}


def grant_scopes(user: User, requested: list[str]) -> list[str]:
    """Клієнт ПРОСИТЬ scopes (форма входу, поле scope), сервер ДАЄ лише ті, що дозволяє роль."""
    return sorted(set(requested) & ROLE_SCOPES[user.role])
```

??? question "Подумай: Тарас у формі входу пише `scope=notes:read users:delete`. Що буде, якщо сервер покладе це в токен як є?"
    ```text
    --- 7. scopes з форми входу: просить клієнт, дає сервер
       токен = запитані scopes; DELETE /v2/users/1 → 200 {'deleted': 1}
       grant_scopes(taras, ...): ['notes:read']
       токен = grant_scopes; DELETE /v2/users/1 → 403 {'detail': 'бракує scope: users:delete'}
    ```

    Звичайний користувач написав `scope=users:delete` у формі — і отримав адмінські права. Перевірка в ендпоінті була правильна, неправильна була **видача**. `grant_scopes` бере перетин запитаного з дозволеним для ролі.

## Два входи — одні правила { #two-entry-points }

API — не єдиний вхід у дані. Telegram-бот, адмін-панель, фонова задача з черги, CLI-команда — кожен виконує ті самі дії. Якщо правило «хто може змінювати» живе в ендпоінті, у бота його не буде. Це та сама біль, що з `rename_note` у простому Python, тільки тепер друга функція живе в іншому файлі й пише її інша людина:

```python title="authz_app.py (фрагмент)"
def bot_edit_v1(app: FastAPI, telegram_id: int, note_id: int, title: str) -> str:
    """Бот перевіряє лише «це наш користувач?» — правило автора забули."""
    ...
    note.title = title


def bot_edit_v2(app: FastAPI, telegram_id: int, note_id: int, title: str) -> str:
    """Те саме, що PATCH /v2: can_read → can_edit → валідація NoteUpdate."""
    ...
    if not can_edit(user, note):
        return "змінювати може лише автор"
    note.title = NoteUpdate(title=title).title
```

??? question "Подумай: API не дає Тарасу змінити нотатку групи. А бот `v1`?"
    ```text
    --- 8. два входи: API і бот
       API: Тарас PATCH /v2/notes/1 → 403
       бот v1: Тарас /edit 1 → змінено: Зламано через бота
       бот v2: Тарас /edit 1 → змінювати може лише автор
       бот v2: Тарас /edit 2 → не знайдено
       бот v2: Олена /edit 1 → змінено: Wi-Fi (з бота)
    ```

    Бот `v1` упізнав Тараса за `telegram_id` — автентифікація є — і змінив нотатку. `v2` кличе ті самі `can_read` і `can_edit`, що й API, і відповідає так само: чужа — «не знайдено», групова — «лише автор».

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    W["браузер / скрипт<br>Authorization: Bearer"] --> API["FastAPI<br>current_user + scopes"]
    B["Telegram<br>update з from.id"] --> BOT["бот<br>telegram_id → user"]
    API --> R["can_read<br>(що бачиш)"]
    BOT --> R
    R --> E{"змінює?<br>can_edit"}
    E -- "ні" --> X["API: 403<br>бот: повідомлення"]
    E -- "так" --> S["NoteUpdate → запис"]
    S --> DB[("дані")]

    class W,B,API,BOT step
    class R,E decision
    class X error
    class S,DB success
```

- **Автентифікація в кожного входу своя** (токен, `from.id` з update Telegram), **авторизація — спільна**: `can_read`, `can_edit`, `NoteUpdate`.
- **Правило в одній функції** — його можна протестувати окремо і неможливо забути в одному з входів, якщо обидва входи викликають саме її. Правило, записане двічі, колись розійдеться.
- Той самий підхід у Django-застосунку з групами: сайт і DRF API читають тими самими selectors, а правило автора винесено в один permission-клас — [Права доступу в Django-книзі](https://nikoriak.dev/notes_chat_app/07_auth_and_security/permissions_full/).

## У News Hub { #news-hub }

News Hub має одну роль — адмін — і жодних об'єктів, що належать окремим користувачам. Тому BOLA в класичному вигляді там немає; є перевірка функції і два входи з одним правилом.

| Рівень | News Hub |
|---|---|
| функція | `dependencies=[AdminDep]` на 14 операціях; `require_admin`: `401` — немає/підроблений токен, `403` — `role` не `admin` ([Крок 8](../tutorials/08_security/admin_jwt.md#admin-dep)) |
| «нічого не забули» | тест обходить усі маршрути й порівнює з `PUBLIC` ([Тести безпеки API на Python: атаки як тести pytest](../tutorials/08_security/security_tests.md#public)) |
| властивості, запис | `NewsPatch` з двома полями, `extra` за замовчуванням: `{"id": 5}` у `PATCH` ігнорується ([ConfigDict у News Hub](../02_typing_and_pydantic/config_dict.md#news-hub)) |
| властивості, відповідь | `NewsOut`, `SourceOut`, `SourceFetchReport` — відповідь `fetch` містить підсумок, а не тіло чужого сервера |
| об'єкти користувачів | підписки бота: `SubscriptionRepository` бере `message.chat.id` з update від Telegram (у режимі webhook — після перевірки секретного заголовка), а не з тексту команди — чужий чат не задати |

### Було → стало: два входи, одне правило { #news-hub-two-entries }

**Було.** «Хто адмін» у News Hub було записано двічі. В API — `role: admin` у JWT, у бота — власний список `BOT_ADMIN_IDS` у `BotSettings` (`cmd_scrape` у `bot/handlers.py`, крок 9). Обидва вирішували одне — «чи можна запустити збір», — але різними даними. Бот з `BOT_ADMIN_IDS` давав `/scrape` навіть тоді, коли адмін-доступ API не налаштовано зовсім. Ліміти теж розходилися: в API — `rate_limit` на `POST /api/scrape*` (`RATE_LIMIT_REQUESTS` = 5 за 60 с), у бота — лише загальний `RateLimitMiddleware`, 20 повідомлень на хвилину на всі команди. Тобто 20 зборів на хвилину.

**Стало.**

- `BOT_ADMIN_IDS` — частина тих самих `AdminSettings` (`telegram_ids`, розбір — `parse_telegram_ids` у `security.py`). Бот бере список через `telegram_admin_ids(load_admin_settings())`: адмін-доступ не налаштовано — адміна немає ніде.
- Помилка в списку зупиняє старт з повідомленням, що саме не так. Раніше був голий `int()`: `ValueError` без пояснення, а цифри інших письмен (`"١٠٠١"`) він мовчки приймав.
- `/scrape` у бота бере межу з тієї самої таблиці `LIMITS["scrape"]`, що й `POST /api/scrape*`. Лічильник — свій на користувача Telegram: `rate:scrape:tg<id>` замість `rate:scrape:<ip>`. Понад межу бот відповідає «Забагато зборів: N за W с; спробуй через T с.». Загальні 20 повідомлень на хвилину лишилися як другий шар.

Перевірка на новому коді — `load_admin_settings` з різними змінними:

```text
API і бот            → [1001, 2002]
лише BOT_ADMIN_IDS   → RuntimeError: BOT_ADMIN_IDS задано, а адмін-доступ — ні: задай JWT_SECRET і ADMIN_PASSWORD_HASH (адмін один для API і бота)
не число             → RuntimeError: BOT_ADMIN_IDS — числові id Telegram через кому, наприклад 1001,2002
нічого               → []
```

Доводять тести `test_bot_admins_are_part_of_admin_settings` і `test_bad_bot_admins_fail_at_start` (`tests/unit/test_security.py`), а також `test_scrape_uses_the_same_rate_limit_as_api` (`tests/integration/test_bot.py`): з межею `(1, 60)` перший `/scrape snapshot` збирає 168 новин, другий отримує «Забагато зборів: 1 за 60 с».

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `get(note_id)` без умови власника | будь-хто читає будь-що за id (BOLA) | фільтр за власником у запиті; залежність, що повертає дозволений об'єкт |
| перевірка власника після завантаження всього списку | повільно й легко забути в одному місці | `WHERE owner_id = :user` у SQL |
| `403` для чужого об'єкта | підтверджує, що id існує | `404`, якщо користувач не має бачити запис |
| правило читання є, правила зміни немає | чужий запис не прочитати, але можна змінити (`rename_note`) | окрема функція `can_edit` у кожній дії, що змінює |
| scopes з форми входу — у токен як є | користувач сам дає собі `admin` | перетин запитаних з дозволеними ролі |
| перевірка ролі в кожному ендпоінті вручну | забудуть в одному | `Security`/`dependencies` на роутері + тест маршрутів |
| `include_in_schema=False` як захист | маршрут працює для всіх | справжня перевірка прав |
| `setattr` з `request.json()` чи `model_dump()` моделі з `extra="allow"` | клієнт задає `owner_id`, `role` | окрема модель запиту з білим списком полів |
| `return row.__dict__` чи модель ORM без `response_model` | хеші, внутрішні id, email у відповіді | окрема модель відповіді |
| правило доступу лише в ендпоінті API | бот, CLI, черга його не мають | функція правила, яку кличуть усі входи |
| роль у токені без перевірки, що користувач ще має цю роль | розжалуваний адмін — адмін до `exp` | короткий строк або читання ролі з бази |

## Налагодження { #debugging }

- **Хто що бачить?** Тест-матриця: кожен користувач × кожен ендпоінт × свій/чужий/груповий об'єкт → очікуваний код. Матриця з прикладу — 3 × 3 рядки в `authz_demo.py`.
- **Які scopes вимагає маршрут?** `app.openapi()["paths"][шлях][метод]["security"]` — FastAPI збирає їх з усього дерева залежностей.
- **Що всередині токена?** `scope` у payload — рядок через пробіл (так вимагає OAuth2), а не список.
- **`403` без пояснення.** Заголовок `WWW-Authenticate` з `scope="…"` каже, якого scope бракує; у `detail` можна писати назву scope — це не секрет.

## Безпека й межі { #security }

- **Авторизацію перевіряє сервер, на кожному запиті.** Сховані кнопки у фронтенді, `include_in_schema=False`, складні id — не захист.
- **Відмовляти за замовчуванням.** Новий маршрут без явної залежності прав має бути помилкою тесту, а не відкритим ендпоінтом.
- **Роль у токені — знімок на момент входу.** Зняли права — вони діють до `exp`. Для критичних прав (видалення, гроші) роль читають з бази на кожен запит.
- **Логуй відмови.** `403` і `404` на чужі id від одного користувача підряд — ознака перебору; це сигнал для ліміту чи блокування.

## Перевір себе { #questions }

1. Чим автентифікація відрізняється від авторизації? Наведи помилку, де перша є, а другої немає.
2. Чим `Security(dep, scopes=[...])` відрізняється від `Depends(dep)`?
3. Чому чужий об'єкт — `404`, а не `403`? Коли `403` чесний?
4. Як отримати BOLA, якщо в ендпоінті є `user: CurrentUser`?
5. Чому `include_in_schema=False` не захищає адмінський маршрут?
6. Як клієнт може отримати адмінський scope, якщо ендпоінт перевіряє scopes правильно?
7. Як `PATCH` з перевіркою власника може все одно змінити власника?
8. Як зробити, щоб бот і API не розійшлися в правилах доступу?
9. Чим роль відрізняється від scope і навіщо обидва?

??? success "Відповіді"

    1. Автентифікація — «хто ти» (токен, сесія), авторизація — «що тобі можна». Помилка: `GET /notes/{id}` вимагає токен, але повертає нотатку за id без перевірки власника.
    2. `Security` — це `Depends`, який додатково передає потрібні scopes у `SecurityScopes` залежності й описує їх в OpenAPI; scopes накопичуються вздовж дерева залежностей.
    3. `403` підтверджує, що запис з таким id існує. `403` чесний, коли користувач запис і так бачить (учасник групи), але дія йому заборонена.
    4. `CurrentUser` лише автентифікує; якщо запис береться `get(id)` без умови `owner_id == user.id`, будь-хто з токеном читає будь-що.
    5. Він ховає маршрут з OpenAPI, але не з мережі: запит на цей шлях обробляється як завжди.
    6. Якщо сервер при вході кладе в токен запитані клієнтом scopes (`form_data.scopes`) без перетину з дозволеними для ролі.
    7. Якщо поля з тіла копіюються в об'єкт без білого списку: `setattr` для кожного ключа з `request.json()`, і `owner_id` серед них.
    8. Правило — одна функція (`can_read`, `can_edit`) і одна модель (`NoteUpdate`), які викликають усі входи; плюс тест на кожен вхід.
    9. Роль описує людину й живе на сервері; scope — дозвіл конкретного токена. Сервер перетворює роль на scopes при вході, тож той самий користувач може отримати токен з меншими правами (скрипт лише на читання).

## Що далі { #next }

[SSRF: що це за атака і як захистити API на Python](ssrf_and_outbound.md) — досі ми перевіряли, хто приходить до сервера; тепер — куди сервер ходить сам від імені користувача.

**Джерела:** FastAPI — [OAuth2 scopes](https://fastapi.tiangolo.com/advanced/security/oauth2-scopes/), [Dependencies in path operation decorators](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-in-path-operation-decorators/); OWASP API Security Top 10 2023 — [API1 Broken Object Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/), [API3 Broken Object Property Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa3-broken-object-property-level-authorization/), [API5 Broken Function Level Authorization](https://owasp.org/API-Security/editions/2023/en/0xa5-broken-function-level-authorization/); [OWASP — Authorization Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html); [RFC 6750 — Bearer Token Usage](https://datatracker.ietf.org/doc/html/rfc6750); Django-книга — [Права доступу](https://nikoriak.dev/notes_chat_app/07_auth_and_security/permissions_full/), [Автентифікація, сесії й права: IDOR](https://nikoriak.dev/notes_chat_app/07_auth_and_security/auth_sessions_permissions/).
