---
title: "Структура проєкту FastAPI: APIRouter, папки і модулі"
description: "Як розкласти великий застосунок FastAPI на файли: APIRouter з prefix і tags, спільна перевірка доступу, include_router і приклад структури папок."
---

# Структура проєкту FastAPI: APIRouter, папки і модулі

**Коротко.** Коли ендпоінтів багато, зроби окремий модуль на кожну тему: нотатки, користувачі, адмінка. У кожному створи `APIRouter` зі своїм `prefix` і `tags`, а в `main.py` підключи їх через `app.include_router()`. Перевірку доступу для всієї теми теж став на роутер, один раз.

> **Що ти винесеш з цього розділу.** Поки ендпоінтів п'ять, вони живуть в одному файлі. Коли їх тридцять, файл перетворюється на стрічку, яку гортаєш хвилину, щоб знайти потрібне. Ти розкладеш застосунок на модулі за темами: нотатки, користувачі, адмінка. Кожен модуль — свій `APIRouter` зі своїм префіксом, тегом і перевіркою доступу, а `main.py` лише збирає їх разом. Код: [`examples/fastapi_core/bigger_app/`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/fastapi_core/bigger_app), версії: FastAPI 0.168.4.

## Історія: файл на тисячу рядків { #story }

API нотаток росте. У `main.py` уже нотатки, користувачі, вхід, адмінка, статистика. Дмитро править «нотатки» в одній гілці git, «адмінку» — в іншій, і під час злиття отримує конфлікт сам із собою: обидві зміни в тому самому файлі. А ще в кожному з десяти адмінських ендпоінтів треба не забути написати `dependencies=[Depends(require_admin)]`.

??? question "Подумай: як ти розклав би такий файл у звичайному Python-проєкті?"
    За темами: модуль на тему, а головний файл лише імпортує й складає. У FastAPI так само. Проблема лише в тому, що декоратор `@app.get` прив'язаний до об'єкта `app` з `main.py`, а імпортувати `app` у кожен модуль і назад — шлях до циклічних імпортів. Потрібен «маленький `app`» для кожного модуля, який потім під'єднують до великого. Це і є `APIRouter`.

## Ідея: міні-застосунок для однієї теми { #idea }

`APIRouter` має ті самі декоратори, що й `FastAPI`: `@router.get`, `@router.post`… Він збирає маршрути, але сам сервером не є. Потім головний застосунок під'єднує його: `app.include_router(router)`.

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    M["app/main.py<br>FastAPI()"]
    B["routers/notes.py<br>prefix=/notes"] --> M
    U["routers/users.py<br>prefix=/users"] --> M
    A["routers/admin.py<br>prefix=/admin + require_admin"] --> M
    D["dependencies.py<br>get_current_user, require_admin"] --> U
    D --> A

    class M success
    class B,U,A step
    class D warning
```

Структура прикладу:

```text
bigger_app/
├── pyproject.toml          # [tool.fastapi] entrypoint = "app.main:app"
└── app/
    ├── __init__.py
    ├── main.py             # лише збирає застосунок
    ├── dependencies.py     # спільні залежності
    └── routers/
        ├── __init__.py
        ├── notes.py
        ├── users.py
        └── admin.py
```

`__init__.py` робить з папки **пакет**: тоді працюють імпорти на кшталт `from ..dependencies import UserDep`.

## Крок 1. Роутер теми { #router }

```python title="app/routers/notes.py"
from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/notes", tags=["notes"])

NOTES = {
    1: {"id": 1, "title": "Купити молоко", "done": False},
    2: {"id": 2, "title": "Вивчити FastAPI", "done": False},
}


@router.get("")
def list_notes() -> list[dict]:
    return list(NOTES.values())


@router.get("/{note_id}")
def get_note(note_id: int) -> dict:
    if note_id not in NOTES:
        raise HTTPException(404, f"Нотатку {note_id} не знайдено")
    return NOTES[note_id]
```

- `prefix="/notes"` — дописується до кожного шляху роутера: `@router.get("/{note_id}")` стає `/notes/{note_id}`. Префікс пишуть один раз, а не в кожному маршруті.
- `tags=["notes"]` — група в `/docs`. Теж один раз на роутер.
- Усередині — звичайні ендпоінти: параметри, тіло, відповіді, `HTTPException` — усе як у попередніх розділах. Повна версія такого роутера, з моделями й сховищем, — у [розділі 7 нотаток](../notes_tutorial/07_project.md).

## Крок 2. Перевірка доступу для всього роутера { #router-dependencies }

Залежності, спільні для кількох роутерів, живуть в окремому модулі. Його імпортують роутери, а не `main.py`:

```python title="app/dependencies.py"
TOKENS = {"secret": "olena", "admin-secret": "admin"}    # у справжньому застосунку — JWT (Частина VIII)


def get_current_user(x_token: Annotated[str, Header()]) -> str:
    if x_token not in TOKENS:
        raise HTTPException(401, "невірний токен")
    return TOKENS[x_token]


def require_admin(user: Annotated[str, Depends(get_current_user)]) -> str:
    if user != "admin":
        raise HTTPException(403, "лише для адміна")
    return user


UserDep = Annotated[str, Depends(get_current_user)]
```

Адмінка ставить перевірку **на роутер**, а не на кожен маршрут:

```python title="app/routers/admin.py"
router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[Depends(require_admin)])


@router.get("/stats")
def stats() -> dict:
    return {"notes": 2}


@router.post("/reindex")
def reindex() -> dict:
    return {"ok": True}
```

??? question "Подумай: хтось додасть до `admin.py` новий маршрут і забуде про перевірку. Що станеться?"
    Нічого поганого: перевірка стоїть на роутері, тож діє на **кожен** його маршрут, і новий теж. Забути її можна, лише створивши маршрут в іншому роутері. Саме тому доступ краще прив'язувати до роутера, ніж до окремих маршрутів.

## Крок 3. Складання в `main.py` { #main }

```python title="app/main.py"
from fastapi import FastAPI

from .routers import admin, notes, users

app = FastAPI(title="Нотатки")
app.include_router(notes.router)
app.include_router(users.router)
app.include_router(admin.router)


@app.get("/health", tags=["system"])
def health() -> dict:
    return {"status": "ok"}
```

`main.py` тепер — зміст книги: що є в застосунку, без подробиць. Запуск — `fastapi dev` з папки `bigger_app`: адресу `app.main:app` команда бере з `pyproject.toml`.

```text
 ⚡️ Starting FastAPI in development mode

 🐍 Using import string: app.main:app

 🌐 Server started at http://127.0.0.1:8000
```

## Результат { #result }

Які маршрути бачить OpenAPI після складання:

```text
1. маршрути застосунку (з OpenAPI)
   GET   /notes             tags=['notes'] params=[]
   GET   /notes/{note_id}   tags=['notes'] params=['path:note_id']
   GET   /users/me          tags=['users'] params=['header:x-token']
   GET   /admin/stats       tags=['admin'] params=['header:x-token']
   POST  /admin/reindex     tags=['admin'] params=['header:x-token']
   GET   /health            tags=['system'] params=[]
```

Префікси дописано, теги розставлено. А ще зверни увагу на `header:x-token` в адмінських маршрутах: функції `stats` і `reindex` не мають жодного параметра, але залежність роутера вимагає заголовок, і FastAPI сам додав його в документацію ([інтеграція з OpenAPI](dependencies.md#openapi)).

Запити:

```text
2. запити
   GET  /notes/1        {}                           → 200 {'id': 1, 'title': 'Купити молоко', 'done': False}
   GET  /notes/9        {}                           → 404 {'detail': 'Нотатку 9 не знайдено'}
   GET  /users/me       {'X-Token': 'secret'}        → 200 {'user': 'olena'}
   GET  /admin/stats    {}                           → 422 [(['header', 'x-token'], 'Field required')]
   GET  /admin/stats    {'X-Token': 'secret'}        → 403 {'detail': 'лише для адміна'}
   GET  /admin/stats    {'X-Token': 'admin-secret'}  → 200 {'notes': 2}
   POST /admin/reindex  {'X-Token': 'admin-secret'}  → 200 {'ok': True}
```

??? question "Подумай: `olena` з правильним токеном отримує `403`, а запит без токена — `422`. Чому не `401` в обох випадках?"
    Без заголовка `X-Token` FastAPI навіть не викликає залежність: обов'язкового параметра немає, тож `422`. З токеном `secret` користувача впізнано (не `401`), але це не адмін — `403 Forbidden`: «я знаю, хто ти, і тобі сюди не можна». `401` був би, якби токен був невідомий. Різниця між `401` і `403` — [Коди відповідей HTTP: список, значення і коли який](../01_http_and_rest/status_codes.md).

## Що ще вміє `include_router` { #include-options }

| Що | Як | Навіщо |
|---|---|---|
| префікс при підключенні | `app.include_router(router, prefix="/v2")` | той самий роутер під іншою адресою, наприклад друга версія API |
| роутер у роутері | `parent.include_router(child)` | вкладені теми: `/admin/users`, `/admin/notes` |
| спільні відповіді в документації | `APIRouter(responses={404: {...}})` | описати `404` один раз для всіх маршрутів роутера |
| залежність для всього застосунку | `FastAPI(dependencies=[...])` | аудит, ключ API для всього сервісу — [Залежності → рівні](dependencies.md#levels) |

Документація FastAPI радить: префікс, теги й залежності, спільні для **всіх** підключень роутера, оголошувати на самому `APIRouter`. Параметри `include_router()` — для того, що стосується лише цього конкретного підключення.

## Далі, у новинах { #news-hub }

Нотатки в [кроці 12](../notes_tutorial/07_project.md) уже розкладені на роутери. Новинний агрегатор News Hub свідомо тримає всі ендпоінти в одному `news_hub/api.py`: так кожен крок книги показує зміни в одному файлі. До кроку 12 файл виріс до сотень рядків, і розкласти його на роутери — тема [Лаби 8](../labs/lab_08_api_routers.md). Там же — як довести, що рефакторинг не змінив поведінку: знімок OpenAPI до і після.

Залежність на рівні групи маршрутів News Hub уже використовує: `dependencies=[AdminDep]` стоїть на кожному адмінському маршруті ([крок 8](../tutorials/08_security/admin_jwt.md)). З роутером її пишуть один раз.

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `from .main import app` у модулі роутера | цикл імпортів: `ImportError: cannot import name 'app' from partially initialized module 'app.main' (most likely due to a circular import)` | у модулі лише `router = APIRouter()`; `app` знає тільки `main.py` |
| забули `app.include_router(router)` | маршрути роутера — `404`, у `/docs` їх немає | кожен роутер підключити в `main.py` |
| `prefix="/notes/"` з косою рискою в кінці | застосунок не стартує: `AssertionError: A path prefix must not end with '/', as the routes will start with '/'` | префікс без `/` у кінці |
| перевірка доступу на кожному маршруті окремо | новий маршрут без перевірки | `APIRouter(dependencies=[...])` |
| папка без `__init__.py` | `ImportError` на відносних імпортах | `__init__.py` у кожній папці пакета |

## Перевір себе { #questions }

1. Чим `APIRouter` відрізняється від `FastAPI`?
2. Маршрут `@router.get("/{note_id}")` у роутері з `prefix="/notes"`. Яка повна адреса?
3. Як зробити так, щоб усі маршрути під `/admin` вимагали прав адміна, не дописуючи перевірку в кожен?
4. Чому модуль роутера не повинен імпортувати `app` з `main.py`?
5. Навіщо `[tool.fastapi] entrypoint` у `pyproject.toml`?

??? success "Відповіді"

    1. `APIRouter` лише збирає маршрути; сервером він не є. `FastAPI` — застосунок, який запускають; роутери під'єднують до нього через `include_router`.
    2. `/notes/{note_id}`.
    3. `APIRouter(prefix="/admin", dependencies=[Depends(require_admin)])`.
    4. Бо `main.py` імпортує роутер, і зустрічний імпорт дає цикл: залежно від порядку рядків — `ImportError` або крихкий код, що ламається від перестановки імпортів. Роутер не має знати про застосунок.
    5. Щоб `fastapi dev` і `fastapi run` знали, де застосунок (`app.main:app`), не шукаючи `main.py` у поточній папці.

## Що далі { #next }

[FastAPI vs Django vs Flask: що обрати для свого проєкту](fastapi_flask_django.md) — той самий API на трьох фреймворках: що з побаченого в цій частині є лише у FastAPI. Практика — [Лаба 8. Рефакторинг на APIRouter](../labs/lab_08_api_routers.md).

**Джерела:** FastAPI — [Bigger Applications — Multiple Files](https://fastapi.tiangolo.com/tutorial/bigger-applications/), [FastAPI CLI](https://fastapi.tiangolo.com/fastapi-cli/).
