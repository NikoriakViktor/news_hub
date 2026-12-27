---
title: "Що таке Dependency Injection: Depends у FastAPI"
description: "Dependency Injection простими словами: функція отримує потрібне ззовні. Як працює Depends у FastAPI, ланцюжок залежностей, yield і сесія бази даних."
---

# Що таке Dependency Injection: Depends у FastAPI

**Коротко.** Dependency Injection означає, що функція не створює потрібне сама, а отримує його ззовні. У FastAPI це робить `Depends`: ти вказуєш функцію, FastAPI викликає її перед ендпоінтом і передає результат. Так ендпоінти отримують сесію бази чи поточного користувача, а в тестах їх легко підмінити.

> **Що ти винесеш з цього розділу.** На одному `hello()` ти побачиш різницю між ручним викликом у Python і `Depends` у FastAPI. Потім простежиш, як залежність може просити іншу залежність, і прочитаєш справжній ендпоінт API нотаток, за яким стоїть база даних. Окремо є лабораторні приклади синтаксису. Код для них: [`examples/fastapi_core/deps_basics_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/fastapi_core/deps_basics_demo.py), версії: FastAPI 0.168.4. Журнал викликів (`журнал: [...]`) показує, які функції FastAPI викликав і в якому порядку.

## 1. Яку проблему вирішує `Depends`?

Почнемо зі звичайного Python. Є функція, яка готує повідомлення, і функція, яка ним користується.

```python
def get_message():
    return "Hello World"


def hello():
    message = get_message()
    return message


print(hello())
```

Прочитай виклик знизу вгору. Ти викликаєш `hello()` без аргументів. Уже всередині вона сама вирішує, що за повідомленням треба звернутися до `get_message()`. Якщо в тесті хочеш подати інший текст, через аргумент зробити це не вийде: функція його не приймає.

Тепер змінимо одне рішення: нехай повідомлення вибирає той, хто викликає `hello`.

```python
def get_message():
    return "Hello World"


def hello(message):
    return message


print(hello(get_message()))
print(hello("Текст для тесту"))
```

Перший виклик повертає той самий `Hello World`. Другий повертає `Текст для тесту`, хоча тіло `hello` не змінилося. Тепер `hello` знає, **що робити з повідомленням**, а той, хто її викликає, визначає, **звідки його взяти**.

Це вже **dependency injection**, або впровадження залежності: потрібне значення передали функції ззовні. Тут немає ані FastAPI, ані бази даних.

## 2. Хто передає аргумент у FastAPI?

У скрипті ти сам написав `hello(get_message())`. У вебзастосунку браузер надсилає `GET /`, а функцію `hello` викликає FastAPI. Треба сказати йому, як заповнити `message`.

```python title="hello_app.py"
from typing import Annotated

from fastapi import Depends, FastAPI

app = FastAPI()


def get_message() -> str:
    return "Hello World"


@app.get("/")
def hello(message: Annotated[str, Depends(get_message)]) -> str:
    return message
```

Прочитай `message: Annotated[str, Depends(get_message)]` так: «Маршруту потрібен аргумент `message`, це рядок. Щоб отримати його значення, виклич `get_message`». `Annotated` тут той самий, що й для `Query` і `Path`: тип, а поруч примітка для FastAPI. Ми передаємо **функцію** `get_message`, без дужок, бо виконати її має FastAPI під час обробки запиту.

Після `GET /` FastAPI бачить `Depends(get_message)`, викликає `get_message()` і отримує `"Hello World"`. Потім він викликає `hello(message="Hello World")`, бере повернуте значення й формує HTTP-відповідь. Якщо відкинути деталі HTTP, виклик можна уявити так:

```python
result = get_message()
hello(message=result)
```

FastAPI не генерує цей код. Він керує викликами функцій, які ми вже написали.

### Зроби запит, а тоді дивись на відповідь

Збережи застосунок як `hello_app.py`. У тому самому каталозі створи `try_hello.py` і запусти `python try_hello.py` у середовищі з FastAPI та HTTPX:

```python title="try_hello.py"
from fastapi.testclient import TestClient

from hello_app import app

with TestClient(app) as client:
    response = client.get("/")
    print(response.status_code, response.json())
```

Побачиш `200 Hello World`. У виклику `client.get("/")` ти не передаєш `message`: значення дає сервер. А якщо імпортуєш `hello` й викличеш її як звичайну Python-функцію, передай `message` явно. Механізм залежностей спрацьовує, коли маршрут викликає FastAPI.

## 3. Той самий принцип в API нотаток

Маємо три маршрути: показати всі нотатки, показати одну, видалити одну. Нотатки лежать у словнику `NOTES`, бази ще немає. Словник ендпоінтам видає функція `get_storage`:

```python title="notes_deps.py · спільна частина"
from typing import Annotated

from fastapi import Depends, FastAPI

app = FastAPI()
NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
    3: {"id": 3, "title": "Подзвонити мамі", "done": True},
}


def get_storage() -> dict[int, dict]:
    return NOTES
```

Варіант, де маршрут сам викликає `get_storage()`:

```python title="notes_deps.py · кожен сам"
@app.get("/notes")
def list_notes() -> list[dict]:
    storage = get_storage()
    return list(storage.values())


@app.get("/notes/{note_id}")
def get_note(note_id: int) -> dict:
    storage = get_storage()
    return storage[note_id]


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int) -> None:
    storage = get_storage()
    del storage[note_id]
```

Спільна функція `get_storage` тут уже є. Але **кожен ендпоінт сам вирішує, коли її викликати**. Тепер перенесемо отримання `storage` у підпис:

```python title="notes_deps.py · через Depends"
StorageDep = Annotated[dict[int, dict], Depends(get_storage)]


@app.get("/notes")
def list_notes(storage: StorageDep) -> list[dict]:
    return list(storage.values())


@app.get("/notes/{note_id}")
def get_note(note_id: int, storage: StorageDep) -> dict:
    return storage[note_id]


@app.delete("/notes/{note_id}", status_code=204)
def delete_note(note_id: int, storage: StorageDep) -> None:
    del storage[note_id]
```

`StorageDep` — просто коротке ім’я для `Annotated[..., Depends(get_storage)]`, щоб не писати його тричі.

Якщо клієнт робить `GET /notes/2`, номер `2` приходить із **URL**, а `storage` приходить із **результату `get_storage()`**. Клієнт не надсилає сховище. Для ендпоінта це два готові аргументи, хоча вони мають різне походження. Саме тут працює той самий принцип, що й у прикладі з `hello`: замість повідомлення тепер передаємо об’єкт для роботи з даними.

## 4. Залежності теж можуть потребувати аргументів

`GET /notes/99` у прикладі вище впаде з `KeyError`: такої нотатки немає. Перевірка «знайди або поверни `404`» потрібна і в `get_note`, і в `delete_note`. Нехай маршрут отримує вже готову нотатку, а функція, яка її шукає, сама отримує сховище:

```python title="notes_deps.py · ланцюжок"
from fastapi import HTTPException


def get_note_or_404(note_id: int, storage: StorageDep) -> dict:
    if note_id not in storage:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return storage[note_id]


NoteDep = Annotated[dict, Depends(get_note_or_404)]


@app.get("/notes/{note_id}")
def get_note(note: NoteDep) -> dict:
    return note
```

Прочитай спочатку підписи: `get_note` просить `note`, а `get_note_or_404` просить `storage` (і номер `note_id` зі шляху). Виконання починається з того, що потрібно підготувати першим:

```text
GET /notes/2
  get_storage()                → готове сховище
  get_note_or_404(2, storage)  → готова нотатка або 404
  get_note(note)               → відповідь
```

Це **граф залежностей**. Тут він виглядає як ланцюжок, але в іншому маршруті може бути кілька гілок. Наприклад, маршрут може просити і нотатку, і поточного користувача. FastAPI готує аргументи кожної функції перед її викликом. Порядок у цьому прикладі випливає з того, кому що потрібно, а не з розташування функцій у файлі. Цей самий ланцюжок із журналом викликів — у [розділі 6 нотаток](../notes_tutorial/06_dependencies.md#sub-dependencies).

## 5. Як пояснити це з погляду архітектури

| Функція сама отримує об’єкт | Готовий об’єкт передають функції |
|---|---|
| Вона знає, кого викликати, щоб отримати дані. | Їй достатньо знати, як використати передане значення. |
| Вибір джерела даних захований у тілі. | Джерело вирішує той, хто готує аргумент. |
| Для тестової заміни треба втрутитися у внутрішній виклик. | У звичайному Python тест може просто передати інший аргумент; у FastAPI можна підмінити функцію-постачальника. |

Тут видно **інверсію керування (IoC)**: у FastAPI фреймворк викликає наш ендпоінт і керує підготовкою його аргументів. А **впровадження залежностей** — передавання цих готових аргументів. Воно можливе і без фреймворку, як у `hello(get_message())`.

## 6. Що запам’ятати

- **Залежність** — те, що потрібно функції для роботи. У документації FastAPI цим словом також називають функцію, яка готує значення, наприклад `get_message`.
- **Dependency Injection** — передати потрібне значення функції ззовні.
- **`Depends`** — спосіб сказати FastAPI, що потрібно моїй функції для роботи і як це отримати.
- **Граф залежностей** — схема того, хто від кого потребує значення. Якщо `get_note_or_404` потребує результату `get_storage`, то спершу готується `storage`.

Якщо можеш пояснити, чому після `client.get("/")` маршруту дістався `message`, ти вже розумієш `Depends`. Далі подивимось, як цей механізм працює в нотатках, коли словник замінено на базу даних.

## Практика: нотатки в базі даних { #practice }

### Хто знаходить нотатку, якщо в ендпоінті немає пошуку?

Олена відкриває нотатку зі списку. Застосунок Тараса просить `GET /notes/2`. У відповіді він очікує готову нотатку або `404`. Але в справжньому ендпоінті, де нотатки вже лежать у базі ([розділ 10 нотаток](../notes_tutorial/10_orm.md)), немає ні SQL, ні навіть аргументу `note_id`:

```python title="notes_app/routers/notes.py · ендпоінт (без docstring і журналу)"
@router.get("/{note_id}", summary="Одна нотатка")
def get_note(note: NoteDep) -> Note:
    return note
```

Звідки взялася `note`? Клієнт не надіслав запис із бази. Він надіслав **номер**. Нотатку підготував сервер, перш ніж викликати `get_note`.

У цьому й суть: **залежність — те, що функції треба для роботи. Впровадження залежності означає, що їй передають це ззовні.** У звичайному Python ти сам передав би готову нотатку в `get_note(note)`. В HTTP-застосунку функцію викликає FastAPI, тому через `Depends` ми вказуємо йому, де взяти аргумент. Напис `note: NoteDep` і є цією домовленістю.

У документації FastAPI словом *dependency* часто називають саму функцію, наприклад `get_session`. Щоб не плутатися, розрізняй: **сесія** (робоче місце для розмови з базою) — те, що потрібно коду, **`get_session`** — функція, яка її надає, **`Depends(get_session)`** — вказівка FastAPI скористатися цією функцією.

### Три різні речі в одному HTTP-запиті

| Річ | У нашому запиті | Хто за неї відповідає |
|---|---|---|
| Вхід від клієнта | `2` у шляху `/notes/2` | FastAPI дістає номер зі шляху та перевіряє тип. |
| Робота до ендпоінта | Сесія, сховище і пошук нотатки | FastAPI запускає функції, зазначені у `Depends`. |
| Робота ендпоінта | `return note` | Ендпоінт вирішує, що повернути. FastAPI формує JSON за `Note`. |

Звичайний `limit=5` або `note_id=2` — це вхід із запиту. Сесія SQLAlchemy — внутрішній об’єкт сервера. Вони можуть зустрітися в одній функції пошуку, але походять із різних місць. Саме тому в `/docs` є поле для номера нотатки, а поля «передайте сесію бази» немає.

### Читаємо залежності від ендпоінта до бази

Ось пов’язані рядки з проєкту [`db_03_orm`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/db_03_orm): файли `db.py`, `storage.py` і `dependencies.py`. Це витяги з наявного коду, а не новий застосунок.

```python title="notes_app · залежності"
# db.py
SessionDep = Annotated[Session, Depends(get_session)]


# storage.py
def get_storage(session: SessionDep) -> NoteStorage:
    return NoteStorage(session)


# dependencies.py
StorageDep = Annotated[NoteStorage, Depends(get_storage)]


def get_note_or_404(note_id: int, storage: StorageDep) -> Note:
    note = storage.get(note_id)
    if note is None:
        raise HTTPException(status_code=404, detail=f"Нотатку {note_id} не знайдено")
    return note


NoteDep = Annotated[Note, Depends(get_note_or_404)]
```

1. **`note: NoteDep`** каже: «дай результат `get_note_or_404`». `NoteDep` — просто коротке ім’я для `Annotated[Note, Depends(get_note_or_404)]`.
2. **`storage: StorageDep`** каже: «щоб шукати нотатку, спочатку дай сховище». Сховище знає, як читати й записувати нотатки. Наприклад, його `get` викликає `self.session.get(NoteRow, note_id)`.
3. **`session: SessionDep`** каже: «щоб створити сховище, дай сесію». Сесію готує `get_session`. У коді `Depends(get_session)` передаємо функцію без дужок, щоб її викликав FastAPI, а не ми в момент імпорту.

Порівняй із розділом 4: імена `StorageDep` і `NoteDep` ті самі, змінилося лише те, **звідки** береться сховище. Ендпоінт цього навіть не помітив.

Читали ми зверху вниз: *що потрібно ендпоінту, а тоді що потрібно його залежностям*. Робота йде у зворотному напрямку:

```text
get_session → сесія → get_storage → сховище → get_note_or_404 → нотатка → get_note
```

Якщо номер коректний, але нотатки немає, `get_note_or_404` зупиняє запит із `404`: `get_note` не викликається. Якщо номер не цілий, FastAPI не викликає функцію пошуку з некоректним значенням і повертає `422`.

### Де відкривається та закривається сесія

Ось [`get_session` з `db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/notes_app/db.py) (без рядків журналу):

```python title="notes_app/db.py · сесія"
def get_session(engine: EngineDep) -> Iterator[Session]:
    """На кожен запит: нова сесія; після відповіді — закрити (незбережене відкотиться)."""
    with Session(engine) as session:
        yield session
```

`with Session(engine)` створює сесію. `engine` — з’єднання застосунку з базою, одне на весь час роботи сервера; його готує ще одна залежність, `get_engine`. На `yield session` функція зупиняється й віддає її FastAPI. Поки пошук і маршрут працюють, сесія відкрита. Потім залежність продовжує роботу, і при виході з `with` сесія закривається; незбережені зміни відкочуються.

Це особливо видно на `PATCH`: ендпоінт змінює поля нотатки, а сесію не відкриває й не закриває. Зберігає зміни (`commit`) саме сховище, у методі `update`. А якщо перенести `commit` у залежність, після `yield`, з’являється нове питання: чи встигне він до того, як клієнт отримає відповідь? З нього починається [наступний розділ](dependencies_lifecycle.md#story).

### Виклич справжній маршрут

З кореня репозиторію перейди в папку `examples/notes_api/db_03_orm`. Змінну `DATABASE_URL` залиш незаданою: тоді нотатки лежатимуть у файлі SQLite поруч, і під час першого старту там з’являться три перші нотатки.

```bash
cd examples/notes_api/db_03_orm
python -m pip install -r requirements.txt
fastapi dev
```

В іншому терміналі:

```text
$ curl http://127.0.0.1:8000/notes/2
{"id":2,"title":"Вивчити FastAPI","done":false}
$ curl http://127.0.0.1:8000/notes/99
{"detail":"Нотатку 99 не знайдено"}
$ curl http://127.0.0.1:8000/notes/abc
{"detail":[{"type":"int_parsing","loc":["path","note_id"],"msg":"Input should be a valid integer, unable to parse string as an integer","input":"abc"}]}
```

Консоль сервера показує весь ланцюжок:

```text
──► GET /notes/2
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=2)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (2,)
    ендпоінт get_note(note=Note(id=2, title='Вивчити FastAPI', done=False))
◄── 200 GET /notes/2 · 260.3 мс
    залежність get_session: закриваємо сесію

──► GET /notes/99
    залежність get_session: відкрили сесію
    залежність get_note_or_404(note_id=99)
    SQL  SELECT notes.id, notes.title, notes.done FROM notes WHERE notes.id = ?   параметри: (99,)
    залежність get_session: закриваємо сесію
◄── 404 GET /notes/99 · 27.7 мс

──► GET /notes/abc
    залежність get_session: відкрили сесію
    залежність get_session: закриваємо сесію
◄── 422 GET /notes/abc · 7.2 мс
```

Порівняй `404` з `422`. У першому випадку пошук працював, але запису немає. У другому сервер не отримав коректного номера для пошуку: сесію він устиг відкрити й закрити, але жодного SQL не виконав.

У [тестах цього проєкту](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/db_03_orm/tests/test_main.py) кожен тест отримує власний порожній файл бази. Послідовність лишається та сама: справжній маршрут, справжнє сховище, але **окрема тестова база**, а не робоча. Як підмінити саму залежність — у [кроці 6](#overrides) нижче.

### Інші залежності нотаток: користувач і ліміт

- **Користувач як значення.** У [розділі 15](../notes_tutorial/15_auth.md#current-user) залежність `get_current_user` читає токен і дає ендпоінту користувача. Сховище отримує його теж і [показує лише його нотатки](../notes_tutorial/16_owner.md#owner-storage): Олена не бачить нотаток Тараса.
- **Перевірка як умова.** У [розділі 14](../notes_tutorial/14_rate_limit.md) залежність `limit_writes` стоїть на всьому роутері. Ендпоінту не треба отримувати від неї значення, достатньо, щоб перевірка пройшла. Якщо вона не пройшла, маршрут не виконується.

## Окремо: лабораторні приклади синтаксису

Нижче — маленькі приклади на тих самих нотатках, без бази. Вони ізолюють окремі правила FastAPI. Повертайся сюди за потреби: параметри, клас, вкладені залежності, перевірка, `yield`, тестова підміна.

### Навіщо взагалі передавати залежності

Уяви, що ти перевіряєш, як API показує список нотаток. Для цього треба всього дві перевірені нотатки. Але функція, яка читає список, сама відкриває робочу базу. Ти хочеш перевірити поведінку функції, а змушений ще й готувати базу. Зробімо так, щоб для тієї самої роботи їй можна було дати інше джерело даних.

Розділимо два рішення. **Функція вирішує, що робити зі з’єднанням. Той, хто її викликає, вирішує, яке з’єднання дати.** Тут з’єднання є залежністю: без нього функція не може виконати свою роботу. Передати його ззовні означає *впровадити залежність*. У звичайному Python це просто передати аргумент.

### Спершу — простий Python { #plain-python }

Функції потрібне з'єднання з базою. Хто його відкриває — сама функція чи той, хто її викликає?

```python title="plain_deps.py"
class Connection:
    def __init__(self, name: str) -> None:
        self.name = name
        print(f"  відкрили {name}")

    def close(self) -> None:
        print(f"  закрили {self.name}")


# 1. Функція сама дістає ресурс
def list_notes() -> list[str]:
    conn = Connection("postgres://прод")     # жорстко прив'язана до справжньої бази
    try:
        return [f"нотатки з {conn.name}"]
    finally:
        conn.close()


# 2. Ресурс передають ззовні
def list_notes_injected(conn: Connection) -> list[str]:
    return [f"нотатки з {conn.name}"]


print("1. сама:"); print(" ", list_notes())
print("2. ззовні, у тесті — своя заміна:")
test_conn = Connection("тестова база")
print(" ", list_notes_injected(test_conn))
test_conn.close()
```

Щоб запустити цей приклад, збережи блок вище у файл `plain_deps.py` і виконай:

```bash
python plain_deps.py
```

Окремо зверни увагу на сам виклик: `list_notes_injected(test_conn)`. Тут ти сам передаєш з’єднання. Далі зробимо HTTP-запит і подивимося, хто передасть аргумент замість тебе.

```text
1. сама:
  відкрили postgres://прод
  закрили postgres://прод
  ['нотатки з postgres://прод']
2. ззовні, у тесті — своя заміна:
  відкрили тестова база
  ['нотатки з тестова база']
  закрили тестова база
```

У прикладі `Connection` лише імітує з’єднання: він нічого не відкриває в мережі, а друкує повідомлення. Подивися на другий виклик. Спочатку зовнішній код створює `test_conn`, потім передає його в `list_notes_injected`, а в кінці закриває. Сам пошук не вирішує, звідки взялося з’єднання. У першому варіанті іншого з’єднання навіть немає куди передати: вибір зроблено всередині функції.

??? question "Подумай: у другому варіанті з'єднання відкриває і закриває той, хто викликає функцію. Хто викликає ендпоінти у FastAPI?"
    Не ми, а сам FastAPI. Отже, і передавати ендпоінту залежності має він. Для цього є `Depends`.

### Проблема { #problem }

У скрипті ми самі написали `list_notes_injected(test_conn)`. У вебзастосунку браузер надсилає HTTP-запит, а функцію маршруту викликає FastAPI. Клієнт може надіслати номер сторінки чи токен, але серверне з’єднання з базою він не надсилає. То звідки FastAPI має взяти аргумент, який потрібен функції?

З імені або типу параметра фреймворк не вгадає, яку базу відкрити чи як визначити поточного користувача. Ми вказуємо йому функцію, яка підготує потрібне значення. Саме для цього тут з’являється `Depends`.

### Як це вирішує FastAPI { #mental-model }

**Ендпоінт просить — FastAPI дає.** Параметр `x: Annotated[T, Depends(get_x)]` означає: «перед викликом ендпоінта виклич `get_x` і передай результат як `x`». У цьому записі `x` — аргумент маршруту, `T` — очікуваний тип, а `get_x` — постачальник значення. `Depends` передає FastAPI інструкцію: **спочатку підготуй значення, потім виклич маршрут із готовим аргументом**. Якщо викликати маршрут напряму, як звичайну функцію Python, потрібно передати аргумент самому: анотація нічого не підставляє.

Далі візьмемо не з’єднання з базою, а простіший випадок: два маршрути, яким потрібні однакові параметри пошуку й пагінації. Вони прийдуть з адреси запиту, FastAPI передасть їх у `common_parameters`, і лише результат цієї функції отримає маршрут. За цим прикладом зручно простежити всі три ролі: **клієнт надсилає дані, залежність готує значення, маршрут ним користується**.

### Крок 1. Спільні параметри двох ендпоінтів { #first }

Тарас просить два списки: усі нотатки (`/notes`) і лише виконані (`/done`). Обидва приймають однакові параметри: пошук `search`, `skip`, `limit`. Писати їх двічі — двічі помилятись. Винесемо їх в одну функцію:

```python
def common_parameters(search: str | None = None, skip: int = 0, limit: int = 10) -> dict:
    return {"search": search, "skip": skip, "limit": limit}


CommonsDep = Annotated[dict, Depends(common_parameters)]


@app.get("/notes")
def list_notes(commons: CommonsDep) -> dict:
    return {"notes": commons}


@app.get("/done")
def list_done(commons: CommonsDep) -> dict:
    return {"done": commons}
```

- `common_parameters` — звичайна функція з параметрами, як у ендпоінта. FastAPI читає її підпис так само, як підпис ендпоінта.
- `Depends(common_parameters)` — «виклич цю функцію сам». Зверни увагу: **без дужок** після імені. Ми передаємо функцію, а не результат її виклику.
- `CommonsDep = Annotated[dict, Depends(common_parameters)]` — псевдонім, щоб не повторювати запис у кожному ендпоінті. Тип `dict` бачать Python і mypy, а `Depends(...)` — FastAPI.

#### Як самому викликати ці маршрути

Повний приклад уже є в репозиторії. З кореня `news_hub` у середовищі з FastAPI та HTTPX запусти його командою:

```bash
python examples/fastapi_core/deps_basics_demo.py
```

А якщо хочеш зробити **один запит самостійно**, створи в корені репозиторію файл `try_depends.py`:

```python title="try_depends.py"
from fastapi.testclient import TestClient

from examples.fastapi_core.deps_basics_demo import LOG, app

with TestClient(app) as client:
    LOG.clear()
    response = client.get("/notes", params={"search": "мол", "limit": 5})
    print(response.status_code, response.json())
    print("журнал:", LOG)
```

Запусти `python try_depends.py`. `client.get(...)` робить HTTP-запит до застосунку без запуску окремого сервера. Ти передаєш лише `search` і `limit`. FastAPI сам викликає `common_parameters` і передає результат у `list_notes`, тому в твоєму виклику немає аргументу `commons`. Заміни цей рядок на `client.get("/done", params={"limit": "abc"})` і подивися, що зміниться у відповіді та журналі.

??? question "Подумай: що відповість `GET /done?limit=abc`? Чи встигне виконатися `common_parameters`?"
    ```text
       GET /notes?search=мол&limit=5  → 200 {'notes': {'search': 'мол', 'skip': 0, 'limit': 5}}
                                        журнал: ['common_parameters']
       GET /done                      → 200 {'done': {'search': None, 'skip': 0, 'limit': 10}}
                                        журнал: ['common_parameters']
       GET /done?limit=abc            → 422 [(['query', 'limit'], 'Input should be a valid integer, unable to parse string as an integer')]
                                        журнал: []
    ```

    Ні. Параметри залежності FastAPI перевіряє так само, як параметри ендпоінта, і **до** виклику функції: на `limit=abc` — `422`, а журнал порожній. Залежність отримує лише перевірені дані.

#### Інтеграція з OpenAPI { #openapi }

Ендпоінт `list_notes` не має жодного параметра `search`, `skip` чи `limit` у своєму підписі. Чи знає про них документація?

```text
   OpenAPI: параметри /notes і /done
   /notes [('search', 'query'), ('skip', 'query'), ('limit', 'query')]
   /done  [('search', 'query'), ('skip', 'query'), ('limit', 'query')]
```

Знає. FastAPI обходить усі залежності ендпоінта і додає їхні параметри до опису API. Тому в `/docs` клієнт бачить `search`, `skip`, `limit` у обох ендпоінтах, а ти написав їх один раз. Те саме з заголовками, тілом і вкладеними залежностями: усе, що залежність вимагає від запиту, потрапляє в OpenAPI.

!!! tip "Лише згрупувати параметри? Модель."
    Якщо залежність тільки збирає й перевіряє поля запиту, як `common_parameters`, документація FastAPI радить простіше — модель параметрів: `commons: Annotated[Commons, Query()]` ([Параметри шляху і запиту → модель](path_and_query.md#query-model)). Саме так Дмитро робить у [розділі 6 нотаток](../notes_tutorial/06_dependencies.md#query-model): там `Pagination` — модель, а не залежність. Залежності потрібні там, де є **логіка**: перевірка доступу, ресурс, який треба відкрити й закрити, обчислення.

### Крок 2. Клас як залежність { #class }

`Depends` приймає будь-що, що можна викликати. Клас теж можна викликати — `Pagination(...)` створює об'єкт. Тоді параметри `__init__` стають параметрами запиту, а ендпоінт отримує готовий об'єкт з підказками в редакторі:

```python
class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10) -> None:
        self.skip, self.limit = skip, limit


@app.get("/v2/notes")
def list_notes_v2(page: Annotated[Pagination, Depends()]) -> dict:  # Depends() = Depends(Pagination)
    return {"skip": page.skip, "limit": page.limit}
```

```text
   GET /v2/notes?skip=20          → 200 {'skip': 20, 'limit': 10}
```

Коли тип і залежність — той самий клас, `Depends()` можна писати без аргументу: FastAPI візьме клас з типу.

### Крок 3. Залежність, яка сама залежить { #sub-dependencies }

Перевірити користувача — це два кроки: дістати токен з заголовка і перевірити його. Кожен крок — своя залежність, і друга просить першу:

```python
def get_token(x_token: Annotated[str, Header()]) -> str:
    return x_token


def get_current_user(token: Annotated[str, Depends(get_token)]) -> str:
    if token != "secret":
        raise HTTPException(401, "невірний токен")
    return "olena"


UserDep = Annotated[str, Depends(get_current_user)]


@app.get("/me")
def me(user: UserDep, token: Annotated[str, Depends(get_token)]) -> dict:
    return {"user": user, "token_len": len(token)}
```

Ендпоінт `/me` просить `get_token` **двічі**: напряму і через `get_current_user`. У тому самому `with TestClient(app) as client` виклич `client.get("/me", headers={"X-Token": "secret"})`. Токен іде в заголовку HTTP-запиту, а не як аргумент `me(...)`.

??? question "Подумай: скільки разів FastAPI викличе `get_token` на один запит?"
    ```text
       GET /me (X-Token: secret)      → 200 {'user': 'olena', 'token_len': 6}
                                        журнал: ['get_token', 'get_current_user', 'ендпоінт /me']
       GET /me (X-Token: wrong)       → 401 {'detail': 'невірний токен'}
                                        журнал: ['get_token', 'get_current_user']
       GET /me (без заголовка)        → 422 [(['header', 'x-token'], 'Field required'), (['header', 'x-token'], 'Field required')]
                                        журнал: []
    ```

    Один. У межах одного запиту FastAPI запам'ятовує результат залежності і віддає його всім, хто просить. Тому дорогу операцію (запит до бази за користувачем) можна просити з кількох місць без зайвої роботи.

    З `401`: `get_current_user` кинула `HTTPException`, і до ендпоінта справа не дійшла. Без заголовка — `422` ще до виклику залежностей. Помилка в `detail` двічі, бо заголовок `X-Token` просять два місця підпису.

Залежності утворюють **дерево**: ендпоінт — корінь, його залежності — гілки, їхні залежності — нижчі гілки. FastAPI обходить дерево знизу вгору для кожного запиту.

### Крок 4. Перевірка без значення: `dependencies=[...]` { #decorator }

Видаляти нотатку може лише користувач з правильним токеном. Але самому ендпоінту ім'я користувача не потрібне. Тоді залежність ставлять у декоратор:

```python
@app.delete("/notes/{note_id}", dependencies=[Depends(get_current_user)])
def delete_note(note_id: int) -> dict:
    return {"deleted": note_id}
```

Виклик через попередній `client`: `client.delete("/notes/3", headers={"X-Token": "secret"})`.

```text
   DELETE /notes/3 (secret)       → 200 {'deleted': 3}
                                    журнал: ['get_token', 'get_current_user', 'ендпоінт delete']
```

Залежність виконалась до ендпоінта, як і раніше, але її значення ніхто не отримує. Перевірку видно одразу в декораторі, і її неможливо «забути» всередині функції.

#### Чотири рівні { #levels }

Та сама функція-залежність працює на чотирьох рівнях:

| Рівень | Запис | Для чого |
|---|---|---|
| параметр ендпоінта | `x: Annotated[T, Depends(get_x)]` | ендпоінту потрібне значення |
| декоратор операції | `@app.get(..., dependencies=[Depends(check)])` | лише перевірка, значення не потрібне |
| роутер | `APIRouter(prefix="/admin", dependencies=[Depends(router_check)])` | усі маршрути модуля: наприклад, усе під `/admin` — лише адміну |
| застосунок | `FastAPI(dependencies=[Depends(audit)])` | кожен ендпоінт: аудит, ключ API для всього сервісу |

Приклад, де працюють три рівні одразу — застосунок, роутер і клас-залежність з [кроку 2](#class):

```python title="ex_levels.py"
app = FastAPI(dependencies=[Depends(audit)])                          # кожен запит
router = APIRouter(prefix="/admin", dependencies=[Depends(router_check)])


class Pagination:
    def __init__(self, skip: int = 0, limit: int = 10):
        self.skip, self.limit = skip, limit


@router.get("/stats")
def stats(p: Annotated[Pagination, Depends()]) -> dict:              # Depends() = Depends(Pagination)
    return {"skip": p.skip, "limit": p.limit, "log": LOG}


@app.get("/notes")
def list_notes() -> dict:
    return {"log": LOG}


app.include_router(router)
```

```text
GET /notes                → {'log': ['audit']}
GET /admin/stats?skip=5   → {'skip': 5, 'limit': 10, 'log': ['audit', 'router_check']}
GET /admin/stats?limit=x  → 422
```

Залежність застосунку спрацювала скрізь, залежність роутера — лише під `/admin`, а помилку в параметрі класу FastAPI перевірив так само, як параметр функції.


### Крок 5. Відкрити — віддати — прибрати: `yield` { #yield }

Деякі ресурси треба не лише створити, а й закрити: з'єднання з базою, файл. Залежність з `yield` робить це в одному місці:

```python
def get_db() -> Iterator[str]:
    LOG.append("відкрили з'єднання")
    try:
        yield "db-1"
    finally:
        LOG.append("закрили з'єднання")


@app.get("/count")
def count(db: Annotated[str, Depends(get_db)]) -> dict:
    ...
```

```text
   GET /count                     → 200 {'db': 'db-1', 'count': 3}
                                    журнал: ["відкрили з'єднання", 'ендпоінт працює з db-1', "закрили з'єднання"]
```

Код до `yield` — підготовка, значення після `yield` отримує ендпоінт, код після `yield` — прибирання, коли ендпоінт закінчив. `try/finally` гарантує прибирання і тоді, коли ендпоінт упав з винятком.

??? question "Подумай: прибирання виконується після ендпоінта. А до того, як клієнт отримав відповідь, чи після?"
    За замовчуванням — **після** відповіді. Для закриття файлу це добре: клієнт не чекає. А для `COMMIT` бази — небезпечно: клієнт отримає `201`, а `COMMIT` може впасти вже потім. Як це керується параметром `scope` — у наступному розділі: [Залежності: час життя і ліміти](dependencies_lifecycle.md#yield-timing).

### Крок 6. Підміна в тестах { #overrides }

Тестувати `/me` зі справжньою перевіркою токена незручно. Залежність можна підмінити, не чіпаючи жодного ендпоінта:

```python
app.dependency_overrides[get_current_user] = lambda: "тестовий користувач"
```

```text
   GET /me (без перевірки токена) → 200 {'user': 'тестовий користувач', 'token_len': 8}
                                    журнал: ['get_token', 'ендпоінт /me']
```

`get_current_user` у журналі немає: FastAPI викликав підміну замість неї. А `get_token` лишився, бо ендпоінт просить його ще й напряму. Після тесту підміну прибирають: `app.dependency_overrides.clear()`. Як це робити у фікстурах — [Тестування FastAPI](../07_testing/testing_fastapi.md).

### Усе разом: журнал одного запиту { #all-together }

Тепер — приклад, де працює все одразу: чотири залежності — перевірка ключа, з'єднання з `yield`, пагінація і сховище нотаток, яке саме залежить від з'єднання й пагінації:

```python title="ex_deps.py"
from collections.abc import Iterator
from typing import Annotated
from fastapi import Depends, FastAPI, Header, HTTPException

app = FastAPI()
log: list[str] = []


def get_connection() -> Iterator[str]:
    log.append("відкрили з'єднання")
    try:
        yield "conn-1"
    finally:
        log.append("закрили з'єднання")


def pagination(skip: int = 0, limit: int = 10) -> dict[str, int]:
    log.append("pagination")
    return {"skip": skip, "limit": min(limit, 100)}


def verify_key(x_api_key: Annotated[str, Header()]) -> str:
    if x_api_key != "secret":
        raise HTTPException(401, "невірний ключ")
    return x_api_key


Conn = Annotated[str, Depends(get_connection)]
Page = Annotated[dict[str, int], Depends(pagination)]


def get_storage(conn: Conn, page: Page) -> str:   # залежність, що сама має залежності
    log.append(f"get_storage({conn})")
    return f"сховище на {conn}, {page}"


@app.get("/notes", dependencies=[Depends(verify_key)])
def list_notes(storage: Annotated[str, Depends(get_storage)], page: Page) -> dict:
    log.append("ендпоінт")
    return {"storage": storage, "page": page}
```

Щоб відтворити цей приклад окремо, збережи попередній блок як `ex_deps.py`. Під імпортами додай `from fastapi.testclient import TestClient`, а в кінці файлу додай блок із викликами нижче. Запусти `python ex_deps.py`.

Чотири запити й журнал викликів після кожного:

```python
c = TestClient(app)
r = c.get("/notes", params={"limit": 500}, headers={"X-API-Key": "secret"})
print(r.status_code, r.json()); print(log)
log.clear(); r = c.get("/notes", headers={"X-API-Key": "wrong"}); print(r.status_code, r.json(), log)
log.clear(); r = c.get("/notes"); print(r.status_code, r.json()["detail"][0]["loc"], log)
app.dependency_overrides[get_connection] = lambda: "fake-conn"
log.clear(); print(c.get("/notes", headers={"X-API-Key": "secret"}).json()["storage"], log)
```

```text
200 {'storage': "сховище на conn-1, {'skip': 0, 'limit': 100}", 'page': {'skip': 0, 'limit': 100}}
["відкрили з'єднання", 'pagination', 'get_storage(conn-1)', 'ендпоінт', "закрили з'єднання"]
401 {'detail': 'невірний ключ'} []
422 ['header', 'x-api-key'] ["відкрили з'єднання", 'pagination', 'get_storage(conn-1)', "закрили з'єднання"]
сховище на fake-conn, {'skip': 0, 'limit': 10} ['pagination', 'get_storage(fake-conn)', 'ендпоінт']
```

Покроково перший запит:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph T1 ["1 · dependencies=[...] першими"]
        direction LR
        a1["verify_key<br>X-API-Key=secret"] --> a2["ok"]
    end
    subgraph T2 ["2 · дерево для get_storage"]
        direction LR
        b1["get_connection<br>до yield"] --> b2["conn-1"]
        b3["pagination<br>limit=500 → 100"] --> b4["{'skip': 0, 'limit': 100}"]
        b2 --> b5["get_storage(conn-1, page)"]
        b4 --> b5
    end
    subgraph T3 ["3 · page для ендпоінта"]
        direction LR
        c1["pagination вже є<br>з кешу запиту"] --> c2["той самий dict"]
    end
    subgraph T4 ["4 · ендпоінт і відповідь"]
        direction LR
        d1["list_notes(storage, page)"] --> d2["200 JSON"] --> d3["get_connection<br>після yield: закрили"]
    end
    T1 --> T2 --> T3 --> T4

    class a1,b1,b3,b5,c1,d1 step
    class a2,b2,b4,c2 decision
    class d2 success
    class d3 warning
```

Що видно з журналу:

| Спостереження | Звідки видно |
|---|---|
| `pagination` викликано **один раз**, хоча її просять `get_storage` і ендпоінт | у журналі одне `'pagination'`: в межах запиту результат залежності кешується |
| код після `yield` виконується **після** ендпоінта | `"закрили з'єднання"` — останній запис |
| `dependencies=[...]` декоратора виконуються першими | при `401` журнал порожній: `verify_key` упала до інших залежностей |
| при `422` інші залежності **вже встигли виконатися** | без заголовка: з'єднання відкрили й закрили, ендпоінт не викликано |
| підміна прибрала справжню залежність повністю | з `dependency_overrides` у журналі немає ні `відкрили`, ні `закрили` |

Останні два рядки важливі для практики. Помилка перевірки не скасовує вже виконаних залежностей, тому `yield`-залежність мусить прибирати за собою в `finally` або в `with`. А підміна працює на рівні функції: замінив `get_connection`, і `get_storage` отримує фейк, навіть не знаючи про це.

### Ресурс на весь час роботи сервера { #lifespan }

Залежність живе один запит. Пул з'єднань, HTTP-клієнт, модель машинного навчання мають жити, поки працює сервер: створити один раз при старті, закрити при зупинці. Для цього є `lifespan` і lifespan-залежності `Depends(..., scope="lifespan")` — [Залежності: час життя і ліміти](dependencies_lifecycle.md#lifespan).

### Далі, у новинах { #news-hub }

Новинний агрегатор — наступний, більший проєкт Дмитра ([як до нього перейти](../notes_tutorial/next.md)). Там той самий ланцюжок, лише з іншими іменами і з `async`. Якщо ти ще не дійшов до новин, цей підрозділ можна пропустити.

!!! tip "Інтерактивна схема"
    [Шлях одного запиту у FastAPI: middleware, роутер, залежності, Pydantic, 200 / 422 / 404 / 429](../interactive/fastapi_request_flow.html){ target=_blank }

Браузер просить `GET /api/news/42`, а в ендпоінті [кроку 3](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/api.py) знову немає ні SQL, ні номера:

```python title="news_hub/api.py · ендпоінт"
@app.get("/api/news/{news_id}", response_model=NewsOut, tags=["news"], summary="Одна новина за id",
         description=GET_NEWS_DOC, responses={404: NEWS_NOT_FOUND})
async def get_news(row: RowDep) -> NewsRow:
    return row
```

Нотатка стала новиною, `NoteDep` — `RowDep`, сховище — **репозиторієм** (об’єкт з операціями «знайди новину», «поверни список»):

```python title="news_hub/api.py · залежності"
SessionDep = Annotated[AsyncSession, Depends(get_db, scope="function")]

def get_repo(session: SessionDep) -> NewsRepository:
    return NewsRepository(session)

RepoDep = Annotated[NewsRepository, Depends(get_repo)]

async def get_news_or_404(news_id: Annotated[int, Path(description="id новини в базі")],
                          repo: RepoDep) -> NewsRow:
    row = await repo.get(news_id)
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=f"новини {news_id} немає")
    return row


RowDep = Annotated[NewsRow, Depends(get_news_or_404)]
```

```text
get_db → сесія → get_repo → репозиторій → get_news_or_404 → новина → get_news
```

Головна відмінність — у [`get_db` з `db.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/news_hub/db.py):

```python title="news_hub/db.py · сесія"
async def get_db() -> AsyncIterator[AsyncSession]:
    """FastAPI Depends: одна сесія (і одна транзакція) на HTTP-запит.

    Ендпоінт відпрацював без винятку → COMMIT; виняток → ROLLBACK; у будь-якому разі сесія закривається.
    """
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
```

У нотатках `commit` робило сховище. Тут його робить сама залежність: після успіху зберігає транзакцію через `commit`, після винятку відкочує через `rollback`, а при виході з `async with` сесія закривається. Ендпоінт `PATCH` змінює поля новини, а сесію не закриває і транзакцію сам не підтверджує. `scope="function"` дає завершити залежність **до відправлення відповіді**. Якщо збереження впаде, клієнт не отримає повідомлення про успіх, який насправді не відбувся. Деталі — у [розділі про сесію на запит](../tutorials/03_sqlalchemy_alembic/session_per_request.md).

**Щоб викликати цей маршрут**, перейди з кореня репозиторію в `steps/03_sqlalchemy_alembic`. У локальному навчальному середовищі залиш `DATABASE_URL` незаданою, щоб використати файл SQLite, а не підключатися до іншої бази.

```bash
cd steps/03_sqlalchemy_alembic
python -m pip install -r requirements.txt
python -m alembic upgrade head
fastapi dev
```

У [локальному Swagger UI](http://127.0.0.1:8000/docs) виконай `POST /api/scrape` з тілом `{"source": "snapshot"}`: це завантажить збережені новини в локальну базу без звернення до новинного сайту. Потім зроби `GET /api/news?limit=1`, скопіюй `id` із відповіді й виклич `curl "http://127.0.0.1:8000/api/news/42"` зі своїм номером. `404` і `422` тут такі самі, як у нотатках.

Ще три залежності, яких у нотатках не було або які там простіші:

- **Скрапер як ресурс.** У тому самому кроці `get_scrapers` дає маршруту збору словник доступних скраперів. Тест може підставити функцію, яка повертає підготовлені новини без звернення до сайту. Ідея та сама, що із сесією: маршрут отримує інструмент ззовні.
- **Перевірка доступу як умова.** У [кроці 8](../tutorials/08_security/admin_jwt.md) `Depends(require_admin)` підключено до захищеного маршруту через `dependencies=[AdminDep]`. Тут маршруту не треба отримувати ім’я адміна, достатньо, щоб перевірка пройшла. Якщо вона не пройшла, маршрут не виконується.
- **Сесія в тестах.** У [тестах цього кроку](https://github.com/NikoriakViktor/news_hub/blob/main/steps/03_sqlalchemy_alembic/tests/conftest.py) підміняють `get_db` тестовою сесією: справжній маршрут, справжній репозиторій, але окрема тестова база.

Усі залежності проєкту по кроках:

| Залежність | Крок | Що дає |
|---|---|---|
| `StoreDep` → `get_store` | [1](../tutorials/01_fastapi_basics/depends_and_lifespan.md) | одне `NewsStore` на весь час роботи: `Depends(get_store, scope="lifespan")` |
| `get_scrapers` | 1 | словник скраперів; у тестах — фейк без мережі |
| `SessionDep` → `get_db` з `yield` | [3](../tutorials/03_sqlalchemy_alembic/index.md) | сесія бази на запит: `commit` після успіху, `rollback` при помилці ([час життя](dependencies_lifecycle.md#yield-timing)) |
| `RowDep` → `get_news_or_404` | [3](../tutorials/03_sqlalchemy_alembic/endpoint_inputs.md) | новина за `news_id` або `404` — до ендпоінта |
| `get_llm_client` | [7](../tutorials/07_llm_api/index.md) | клієнт LLM; у тестах — `FakeLLM` |
| `AdminDep` у `dependencies=[AdminDep]` | [8](../tutorials/08_security/index.md) | перевірка JWT: `401` / `403` до ендпоінта |

### Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `Depends(get_storage())` — з дужками | функцію викликано один раз при імпорті, а не на кожен запит: `TypeError`, якщо їй потрібні аргументи | `Depends(get_storage)` |
| `storage = Depends(get_storage)` без `Annotated` | працює, але залежність стоїть на місці значення за замовчуванням і не виноситься в псевдонім | `storage: Annotated[NoteStorage, Depends(get_storage)]` або `StorageDep` |
| глобальна змінна замість залежності | тести бачать дані одне одного, підміна — лише `monkeypatch` | залежність + `dependency_overrides` |
| прибирання після `yield` без `try/finally` | при винятку ресурс не закривається | `try: yield x` / `finally: close()` або `with` |
| забули `app.dependency_overrides.clear()` | підміна з одного тесту протікає в інші | очищати у фікстурі після `yield` |
| залежність лише групує параметри запиту | зайвий шар | модель параметрів з `Query()` |

### Налагодження { #debugging }

- Додай тимчасовий журнал викликів, як `log` вище: так видно порядок, кешування і чи викликається прибирання.
- `/openapi.json` показує параметри залежностей як параметри ендпоінта (`skip`, `limit`, заголовок `x-api-key`). Звідти видно, що клієнт мусить передати.
- `AttributeError: 'State' object has no attribute ...` у тесті означає, що `lifespan` не запустився: потрібен `with TestClient(app)`.

### Безпека { #security }

- Перевірки доступу — залежностями: `dependencies=[Depends(verify_key)]` чи на весь роутер. Вони виконуються до ендпоінта, і про них неможливо «забути» всередині функції.
- Секрети порівнюй `hmac.compare_digest`, а не `==`, щоб час порівняння не підказував, скільки символів збіглось. У прикладі вище `!=` — для простоти; у News Hub так не роблять ([крок 8](../tutorials/08_security/index.md)).
- `dependency_overrides` — лише для тестів. У робочому коді підміна перевірки доступу — діра.

### Перевір себе { #questions }

1. Що означає `x: Annotated[T, Depends(get_x)]`? Чому `get_x` без дужок?
2. Ендпоінт не має параметра `limit`, а `/docs` його показує. Звідки він?
3. Залежність потрібна двом іншим залежностям в одному запиті. Скільки разів вона виконається?
4. Чим `user: UserDep` у параметрах відрізняється від `dependencies=[Depends(get_current_user)]`?
5. Чому в прикладі «усе разом» при `422` з'єднання все одно відкрили?
6. Що підмінити в тесті, щоб API нотаток не чіпав справжню базу?
7. Як застосувати перевірку до всіх маршрутів під `/admin`, не дописуючи її в кожен?

??? success "Відповіді"

    1. Перед викликом ендпоінта виклич `get_x` і передай результат як `x`; `T` — тип для mypy і `/docs`. Без дужок, бо передаємо саму функцію: викликати її на кожен запит буде FastAPI.
    2. З залежності: FastAPI додає параметри всіх залежностей ендпоінта до його опису в OpenAPI.
    3. Один: у межах запиту результат кешується.
    4. У параметрах ендпоінт отримує значення (ім'я користувача). У `dependencies=[...]` залежність лише виконується — як перевірка, значення нікому не передається.
    5. FastAPI спершу обчислює всі залежності й параметри, збирає помилки і лише потім відповідає `422`. Тому `yield`-залежність має прибирати в `finally`.
    6. Те, що дає базу: `app.dependency_overrides[get_session]` (або `get_storage`) — функція, яка повертає тестову сесію чи сховище з кількома нотатками. Так само в новинах `app.dependency_overrides[get_scrapers]` — словник з фейковими скраперами, щоб агрегатор не ходив у мережу.
    7. `APIRouter(prefix="/admin", dependencies=[Depends(check)])` — докладно в розділі [Більший застосунок](routers.md).

### Що далі { #next }

[FastAPI lifespan і Depends з yield: коли що закривається](dependencies_lifecycle.md) — коли саме виконується прибирання після `yield`, ресурси на весь час роботи сервера і ліміт одночасних викликів.

**Глибше.** У книзі «Архітектура і патерни на Python»: [Composition Root](https://nikoriak.dev/python-architecture-patterns/architecture/composition_root/) — де складати залежності, коли фреймворку немає.

**Джерела:** FastAPI — [Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/) (розділ «Integrated with OpenAPI»), [Classes as Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/classes-as-dependencies/), [Sub-dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/sub-dependencies/), [Dependencies in path operation decorators](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-in-path-operation-decorators/), [Global Dependencies](https://fastapi.tiangolo.com/tutorial/dependencies/global-dependencies/), [Dependencies with yield](https://fastapi.tiangolo.com/tutorial/dependencies/dependencies-with-yield/), [Testing Dependencies with Overrides](https://fastapi.tiangolo.com/advanced/testing-dependencies/).
