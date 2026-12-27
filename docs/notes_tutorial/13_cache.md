---
title: "Кеш Redis у FastAPI: приклад і як його скидати"
description: "Як додати кеш Redis до FastAPI: ключ і TTL, повторний запит без SQL, застарілі дані та скидання кешу одним INCR, порівняння з кешем Django."
---

# Кеш Redis у FastAPI: приклад і як його скидати { #cache }

**Коротко.** Redis зберігає готові відповіді в пам'яті, тож повторний запит не йде в базу. Збери ключ з усіх параметрів запиту, задай запису термін життя (TTL), а після кожної зміни даних скидай кеш. Найпростіше це зробити номером версії в ключі, який збільшує одна команда `INCR`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 13 з 24 · [← 12. Middleware: код навколо запиту](12_middleware.md) · [14. Rate limiting: помилка 429 →](14_rate_limit.md)
> Код: [`mw_03_redis_cache/notes_app/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/notes_app/cache.py), [`mw_03_redis_cache/notes_app/dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/notes_app/dependencies.py), [тести кроку](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_03_redis_cache/tests/test_main.py); Django для порівняння — [`django_mw/notes/views.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/django_mw/notes/views.py).
> Теорія: [Redis: основи](../06_middleware_cache_jobs/redis_basics.md), [Кешування](../06_middleware_cache_jobs/caching.md), [інвалідація кешу](../06_middleware_cache_jobs/caching.md#invalidation).

> **Що ти винесеш з цього розділу.** Ти познайомишся з **Redis** — сховищем «ключ → значення» в пам'яті — і покладеш у нього список нотаток: другий однаковий запит обійдеться без жодного SQL. Ти навчишся складати ключ кешу так, щоб порядок параметрів не мав значення, і скидати застарілий кеш одним `INCR` замість пошуку й видалення ключів. Ти побачиш «застарілий кеш» наживо — і зрозумієш, чому кешувати можна лише там, де знаєш, коли дані змінюються. І знову: ендпоінти не зміняться жодним символом. Наприкінці — те саме вбудованим кешем Django.

## Де ми зараз { #where }

Після [розділу 12](12_middleware.md) кожна відповідь має `X-Process-Time`. Тарас дивиться на ці цифри і помічає:

```text
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 1-й раз
200 18.4ms
```

Кожен `GET /notes` — це `SELECT` у базі, навіть коли нотатки ніхто не чіпав годину.

## Історія: «Список відкривається щоразу, як уперше» { #story }

— Мій застосунок оновлює список нотаток щоразу, коли користувач повертається на головний екран, — пояснює Тарас. — Це десятки разів за хвилину. І щоразу сервер думає, ніби бачить цей запит уперше.

Дмитро: «А якщо запам'ятати відповідь? Перший раз — з бази, і покласти поруч. Наступні — з того, що поклали. А коли нотатку змінили — викинути запам'ятоване».

І ловить себе на тому, що сам робить так само зі стрічками новин: оновлює ті самі сайти по кілька разів на годину, хоча там нічого не змінилось. Майбутньому боту знадобиться те саме: зібрати один раз, а віддавати з запам'ятованого.

??? question "Подумай: а чому б не зберігати список просто в змінній Python усередині сервера, як колись словник нотаток?"
    Три причини. Перша: на сервері зазвичай кілька процесів (`fastapi run --workers 4`), у кожного своя пам'ять — і свій «запам'ятований» список. Процес 1 скинув свій список після зміни, а процес 3 досі віддає старий. Друга: змінна зникає під час перезапуску — так само, як колись зникли нотатки ([розділ 8](08_raw_sql.md)). Третя: змінну треба самому чистити за часом, інакше пам'ять росте.

    Потрібне одне **спільне** місце для всіх процесів, швидке і з вбудованим «терміном придатності». Це Redis.

## Ідея: стікер на холодильнику { #idea }

У родині Дмитра є правило: хто перший дізнався розклад автобусів на сьогодні — пише його на стікер і клеїть на холодильник. Решта не дзвонять у довідкову, а дивляться на стікер. Стікер написаний на сьогодні — завтра він уже нічого не варт, і його викидають.

- **Довідкова** — база даних: знає все точно, але кожен дзвінок забирає час.
- **Стікер на холодильнику** — кеш: швидко, видно всім у квартирі, але може застаріти.
- **«На сьогодні»** — TTL, час життя запису.
- **Автобус змінив розклад** — хто дізнався, той зриває стікер. Це інвалідація кешу.

??? question "Подумай: що станеться, якщо розклад змінився, а стікер ніхто не зірвав?"
    Усі весь день їздитимуть за старим розкладом. Кеш **швидкий, але може брехати**. Тому найважче в кешуванні — не покласти і не прочитати, а вчасно викинути. Ми зловимо цю «брехню» наживо в [результаті](#stale).

## Теорія: Redis { #theory-redis }

**Redis** — окремий сервер, який тримає дані **в пам'яті** у вигляді «ключ → значення». Ключ — рядок, значення — рядок, число, список, множина. Читання й запис — частки мілісекунди. Кілька процесів API підключаються до одного Redis — і бачать ті самі ключі.

Команди, які знадобляться:

| Команда | Що робить | Python (`redis-py`) |
|---|---|---|
| `SET key value EX 60` | записати і задати час життя 60 с | `redis.set(key, value, ex=60)` |
| `GET key` | прочитати; ключа немає — `nil` | `redis.get(key)` → `None` |
| `INCR key` | +1 до числа; ключа немає — створити з 1 | `redis.incr(key)` |
| `TTL key` | скільки секунд ще житиме ключ | `redis.ttl(key)` |
| `KEYS pattern` | які ключі є (лише для навчання й налагодження — на великій базі повільно) | `redis.keys(pattern)` |

Запустити справжній Redis на своєму комп'ютері — одна команда Docker:

```bash
docker run -d --name notes-redis -p 6379:6379 redis:7-alpine
```

А якщо Docker немає? Для навчання й тестів є **fakeredis** — бібліотека, яка поводиться як Redis, але живе в пам'яті процесу Python. Зовні — той самий клієнт з тими самими методами. Детальніше — [Redis: fakeredis](../06_middleware_cache_jobs/redis_basics.md#fakeredis).

### Як кешуємо: cache-aside { #theory-cache-aside }

Найпоширеніша схема — **cache-aside** («кеш збоку»): застосунок сам дивиться в кеш і сам його заповнює.

```mermaid
flowchart TD
    req["GET /notes?..."] --> key["скласти ключ<br>з параметрів"]
    key --> get{"Redis GET key"}
    get -->|є — HIT| hit["віддати з кешу<br>без SQL"]
    get -->|немає — MISS| sql["SELECT у базі"]
    sql --> set["Redis SET key EX 60"]
    set --> resp["віддати клієнту"]
    write["POST / PATCH / DELETE"] --> commit["COMMIT у базі"]
    commit --> incr["Redis INCR notes:version<br>старі ключі більше не читаються"]
    class req,key,sql,set,write,commit step;
    class get decision;
    class hit,resp success;
    class incr warning;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

### Ключ: версія + параметри { #theory-key }

`GET /notes`, `GET /notes?search=мол` і `GET /notes?done=true` — різні списки. Тому ключ містить **усі параметри**, від яких залежить відповідь:

```text
notes:list:v0:done=None&limit=10&search=&skip=0
```

Параметри відсортовано: `?limit=10&skip=0` і `?skip=0&limit=10` дають той самий ключ.

А `v0` — **номер версії** кешу. Він лежить окремим ключем `notes:version`. Коли нотатки змінюються, ми робимо `INCR notes:version` — і всі нові запити складають ключі з `v1`. Старі ключі `v0` ніхто більше не прочитає, а Redis сам видалить їх, коли мине їхній TTL.

??? question "Подумай: а чому не видалити старі ключі одразу — знайти всі `notes:list:*` і зробити `DEL`?"
    Щоб видалити, їх треба спершу **знайти**. Різних списків може бути тисячі (кожен пошуковий запит — свій ключ), а пошук ключів за шаблоном (`KEYS`, `SCAN`) проходить по всьому Redis — повільно і блокує інших. Один `INCR` — це одна дія, яка «скидає» всі списки разом, хоч їх десять, хоч мільйон. Ціна — старі ключі ще до 60 секунд займають пам'ять. Інші способи і їхні пастки — у [Кешування: інвалідація](../06_middleware_cache_jobs/caching.md#invalidation).

## Зміна в коді: `cache.py` { #change-cache }

Новий файл кроку [`mw_03_redis_cache`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_03_redis_cache). Три частини.

**Підключення до Redis** — залежність, яка створюється один раз під час старту (`scope="lifespan"`), як engine бази в [розділі 9](09_engine.md):

```python
def get_redis() -> Iterator[Redis]:
    """Під час старту: підключення до Redis. Під час зупинки: закрити."""
    url = os.environ.get("REDIS_URL")
    if url:
        client = Redis.from_url(url, decode_responses=True)    # decode_responses: str замість bytes
        client.ping()                                         # Redis не запущений → помилка одразу під час старту
        log_step("залежність get_redis: підключились до Redis", url=url)
    else:
        client = fakeredis.FakeRedis(server=fakeredis.FakeServer(), decode_responses=True)
        log_step("залежність get_redis: REDIS_URL не задано — Redis у пам'яті процесу (fakeredis)")
    try:
        yield client
    finally:
        client.close()
        log_step("залежність get_redis: закрили підключення (зупинка сервера)")


RedisDep = Annotated[Redis, Depends(get_redis, scope="lifespan")]
```

`REDIS_URL` задано — справжній Redis. Не задано — fakeredis: сервер запускається одразу, тести не потребують Docker. `FakeServer()` — нове порожнє «сховище» на кожен старт, як свіжий Redis.

**`NoteCache`** — ключ, прочитати, записати, скинути:

```python
class NoteCache:
    """Збережені списки нотаток. Значення в Redis — рядок JSON."""

    VERSION_KEY = "notes:version"

    def __init__(self, redis: Redis) -> None:
        self.redis = redis

    def key(self, **params: object) -> str:
        """Ключ = версія + параметри запиту. sorted: порядок параметрів не впливає на ключ."""
        version = int(self.redis.get(self.VERSION_KEY) or 0)
        return f"notes:list:v{version}:" + urlencode(sorted(params.items()))

    def get(self, key: str) -> list[dict] | None:
        raw = self.redis.get(key)
        log_step(f"Redis  GET {key} → {'є (HIT)' if raw is not None else 'немає (MISS)'}")
        return None if raw is None else json.loads(raw)

    def set(self, key: str, notes: list[dict]) -> None:
        self.redis.set(key, json.dumps(notes, ensure_ascii=False), ex=CACHE_TTL)
        log_step(f"Redis  SET {key} EX {CACHE_TTL}")

    def invalidate(self) -> None:
        version = self.redis.incr(self.VERSION_KEY)
        log_step(f"Redis  INCR {self.VERSION_KEY} → {version}   (старі списки більше не читаються)")
```

Redis зберігає рядки, тому список нотаток іде туди як JSON (`json.dumps`), а назад — `json.loads`.

**`CachedNoteStorage`** — те саме сховище з [розділу 10](10_orm.md), але з кешем:

```python
class CachedNoteStorage(NoteStorage):
    """NoteStorage з кешем. Ендпоінти не знають про кеш: для них це те саме сховище."""

    def __init__(self, session: Session, cache: NoteCache) -> None:
        super().__init__(session)
        self.cache = cache

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        key = self.cache.key(search=search, done=done, skip=skip, limit=limit)
        cached = self.cache.get(key)
        if cached is not None:
            return [Note(**note) for note in cached]              # без SQL
        notes = super().list(search=search, done=done, skip=skip, limit=limit)
        self.cache.set(key, [note.model_dump() for note in notes])
        return notes

    # Запис: спершу база (commit усередині методу), потім — скинути кеш.
    def create(self, data: NoteCreate) -> Note:
        note = super().create(data)
        self.cache.invalidate()
        return note
    # update і delete — так само: super(), потім invalidate()
```

`CachedNoteStorage` **наслідує** `NoteStorage`: усе, що не перевизначено (наприклад, `get` за id), працює як раніше. А `list`, `create`, `update`, `delete` спершу роблять «нове», а базову роботу передають `super()`.

??? question "Подумай: чому `invalidate()` іде ПІСЛЯ `super().create(...)`, а не перед ним?"
    Якщо скинути кеш **до** запису, між `INCR` і `COMMIT` може встигнути інший запит: побачить нову версію, промахнеться (`MISS`), прочитає з бази **старий** список (нової нотатки ще немає) — і покладе його в кеш з новою версією. Тоді застарілий список проживе всі 60 секунд. Скидаємо **після** `COMMIT` — і перший промах після скидання гарантовано бачить нові дані. Метод `create` усередині вже зробив `commit()` ([розділ 10](10_orm.md)), тож `invalidate()` іде після нього. Детально про таку гонитву — [Кешування: гонитва](../06_middleware_cache_jobs/caching.md#race).

## Зміна в коді: `dependencies.py` { #change-deps }

```python
def get_cached_storage(session: SessionDep, redis: RedisDep) -> NoteStorage:
    """Сховище на один запит: сесія цього запиту + кеш у Redis (один клієнт на весь сервер)."""
    return CachedNoteStorage(session, NoteCache(redis))


# Ім'я StorageDep те саме, тому routers/notes.py не змінився жодним символом
StorageDep = Annotated[NoteStorage, Depends(get_cached_storage)]
```

Змінилось одне: яку функцію викликає `StorageDep`. Роутер, ендпоінти, `NoteDep` — без змін. Так само, як у розділах 8–11, коли під ендпоінтами словник змінився на SQLite, а SQLite — на ORM.

??? question "Подумай: чому кеш не зробили middleware? Middleware теж бачить кожен `GET /notes` і міг би запам'ятовувати відповідь."
    Middleware знає лише HTTP: адресу, заголовки, тіло. Він **не знає**, коли нотатки змінились — скажімо, `PATCH /notes/2` змінює список, а `GET /health` — ні; `POST /notes` з помилкою `422` теж нічого не змінює. Довелося б у middleware дублювати знання про те, які запити що змінюють. Сховище ж знає точно: щойно `create` зробив `COMMIT` — список застарів. Кешуємо там, де відомо **і що читаємо, і коли змінюємо**. (Новинний агрегатор книги таки скидає кеш у middleware — але з умовою «успішний запис у новини», див. [розділ 24](next.md).)

## Результат { #result }

Запускаємо справжній Redis і сервер:

```bash
docker run -d --rm --name notes-redis -p 6379:6379 redis:7-alpine
REDIS_URL=redis://localhost:6379/0 fastapi dev
```

(Нижче Redis був на порту 6392, сервер — на 8444; виводи — з одного запуску.)

```text
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 1-й раз
200 18.4ms
$ curl -s -o /dev/null -w "%{http_code} %header{x-process-time}\n" http://127.0.0.1:8444/notes   # 2-й раз
200 1.7ms
$ curl -s -o /dev/null -w "%{http_code}\n" "http://127.0.0.1:8444/notes?limit=10&skip=0"
200
$ redis-cli KEYS "*"
notes:list:v0:done=None&limit=10&search=&skip=0
$ redis-cli TTL "notes:list:v0:done=None&limit=10&search=&skip=0"
60
$ redis-cli GET "notes:list:v0:done=None&limit=10&search=&skip=0"
[{"id": 1, "title": "Купити молоко", "done": false, "content": ""}, {"id": 2, "title": "Вивчити FastAPI", "done": false, "content": ""}, {"id": 3, "title": "Подзвонити мамі", "done": true, "content": ""}]
```

(`redis-cli` — через `docker exec notes-redis redis-cli ...`.) 18.4 мс → 1.7 мс. У Redis — один ключ: третій запит з явними `?limit=10&skip=0` потрапив у той самий, бо FastAPI підставив ті самі значення за замовчуванням, а ключ складається з уже перевірених параметрів.

Консоль сервера:

```text
    залежність get_redis: підключились до Redis(url='redis://localhost:6392/0')

──► GET /notes
  middleware add_request_id: ДО — номер запиту 8ece3577
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='', done=None)
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE (notes.title LIKE '%' || ? || '%') ORDER BY notes.id LIMIT ? OFFSET ?   параметри: ('', 10, 0)
    Redis  SET notes:list:v0:done=None&limit=10&search=&skip=0 EX 60
  middleware add_process_time: ПІСЛЯ — 18.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes · 18.9 мс

──► GET /notes
  middleware add_request_id: ДО — номер запиту ba82424a
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    ендпоінт list_notes(page=Pagination(skip=0, limit=10), search='', done=None)
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → є (HIT)
  middleware add_process_time: ПІСЛЯ — 1.7 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /notes · 2.0 мс
```

Другий запит — **жодного рядка `SQL`**. Сесія відкривається (залежність `get_session` не знає про кеш), але сесія SQLAlchemy бере з'єднання з базою лише тоді, коли треба виконати запит. Тут не треба.

Без `REDIS_URL` той самий сервер стартує з fakeredis:

```text
    залежність get_redis: REDIS_URL не задано — Redis у пам'яті процесу (fakeredis)
...
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
```

### Кеш бреше: зміна повз API { #stale }

Тепер Дмитро додає нотатку **напряму в базу**, оминаючи API — як це зробив би інший скрипт чи адміністратор:

```text
$ sqlite3 notes.db "INSERT INTO notes (title, done, content) VALUES ('Повз API', 0, '')"
$ curl -s http://127.0.0.1:8444/notes | python -c "import json,sys; print([n[\"title\"] for n in json.load(sys.stdin)])"
['Купити молоко', 'Вивчити FastAPI', 'Подзвонити мамі']
```

Нотатка в базі є, а API її не показує: відповідь іде з кешу (у консолі — `HIT`). Сховище не знало про цю зміну — і не скинуло кеш. Тепер створимо нотатку **через API**:

```text
$ curl -s -X POST http://127.0.0.1:8444/notes -H "Content-Type: application/json" -d '{"title": "Через API"}'
{"id":5,"title":"Через API","done":false,"content":""}
$ curl -s http://127.0.0.1:8444/notes | python -c "…"
['Купити молоко', 'Вивчити FastAPI', 'Подзвонити мамі', 'Повз API', 'Через API']
$ redis-cli KEYS "*"
notes:list:v1:done=None&limit=10&search=&skip=0
notes:version
notes:list:v0:done=None&limit=10&search=&skip=0
$ redis-cli GET notes:version
1
```

```text
──► POST /notes   тіло: {"title": "Через API"}
    ...
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('Через API', 0, '')
    SQL  COMMIT
    SQL  SELECT notes.id, notes.title, notes.done, notes.content FROM notes WHERE notes.id = ?   параметри: (5,)
    Redis  INCR notes:version → 1   (старі списки більше не читаються)
◄── 201 POST /notes · 19.8 мс

──► GET /notes
    ...
    Redis  GET notes:list:v1:done=None&limit=10&search=&skip=0 → немає (MISS)
    SQL  SELECT notes.id, ...
    Redis  SET notes:list:v1:done=None&limit=10&search=&skip=0 EX 60
◄── 200 GET /notes · 4.6 мс
```

`INCR` після `COMMIT` → нова версія `v1` → промах → свіжий `SELECT` — і в списку з'явились **обидві** нотатки, зокрема «Повз API». Старий ключ `v0` ще лежить, але його ніхто не читає; через хвилину Redis його прибере. Id нової нотатки — 5: четвертий зайняла «Повз API».

??? question "Подумай: «Повз API» була б невидимою до 60 секунд, якби ніхто нічого не створив. Це помилка коду?"
    Це **ціна кешу**, а не помилка: кеш знає лише про зміни, які пройшли через сховище. Тому TTL — страховка «не брехати довше, ніж N секунд», а головне правило — **усі записи йдуть через одне місце**, яке скидає кеш. Тест `test_list_is_cached_until_write` фіксує саме цю поведінку.

## Правило { #rule }

- Кеш — спільний для всіх процесів, тому він в окремому сервері (Redis), а не в змінній Python.
- Ключ містить усе, від чого залежить відповідь; параметри відсортовано.
- Кожен запис у кеш — з TTL (`EX 60`): навіть забутий кеш колись зникне.
- Скидаємо кеш **після** `COMMIT`; номер версії в ключі скидає всі списки одним `INCR`.
- Кеш живе там, де відомо, коли дані змінюються, — у сховищі, а не в ендпоінті й не в middleware.

## Як це в Django { #django }

У Django кеш **вбудований**: `from django.core.cache import cache`. Бекенд — у `settings.CACHES`. Ось [`django_mw/notes_site/settings.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/django_mw/notes_site/settings.py):

```python
if os.environ.get("REDIS_URL"):
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.redis.RedisCache",
                          "LOCATION": os.environ["REDIS_URL"]}}
else:
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
```

А view списку робить те саме, що `CachedNoteStorage`, — і консоль `runserver` показує той самий `MISS → HIT → incr`:

```text
    view notes (GET): cache.get notes:list:v0:limit=10&search= → немає (MISS)
    view notes (GET): cache.set notes:list:v0:limit=10&search= timeout=60
...
    view notes (GET): cache.get notes:list:v0:limit=10&search= → є (HIT)
...
    view notes (POST): створили 4; cache.incr notes:version → 1
```

| Що | Django | FastAPI |
|---|---|---|
| де кеш | вбудований: `django.core.cache.cache` | свій вибір: `redis-py` (тут), `cashews`, `fastapi-cache2`… |
| бекенд Redis | `RedisCache` у `CACHES` (Django 4+) | `Redis.from_url(REDIS_URL)` у залежності `scope="lifespan"` |
| без Redis | `LocMemCache` (пам'ять процесу) | fakeredis |
| прочитати / записати | `cache.get(key)` / `cache.set(key, value, timeout=60)` | `redis.get(key)` / `redis.set(key, json, ex=60)` |
| серіалізація | Django сам (pickle) | ми: `json.dumps` / `json.loads` |
| версії ключів | вбудовано: `cache.set(..., version=2)`, `cache.incr_version(key)` | номер версії в ключі руками |
| кеш однієї view | декоратор `@cache_page(60)` | немає вбудованого |
| кеш усього сайту | **middleware**: `UpdateCacheMiddleware` + `FetchFromCacheMiddleware` | немає вбудованого |

Цікаво: Django пропонує кеш **цілих відповідей** саме як middleware. Він працює для сторінок, які однакові для всіх, і скидається лише за часом — про нотатки він нічого не знає. Для API з частими змінами Django-розробники теж обирають `cache.get/set` у коді, як ми.

Офіційно: [Django cache: Redis](https://docs.djangoproject.com/en/5.2/topics/cache/#redis), [низькорівневий API](https://docs.djangoproject.com/en/5.2/topics/cache/#basic-usage), [версії](https://docs.djangoproject.com/en/5.2/topics/cache/#cache-versioning), [кеш усього сайту](https://docs.djangoproject.com/en/5.2/topics/cache/#the-per-site-cache), [кеш однієї view](https://docs.djangoproject.com/en/5.2/topics/cache/#the-per-view-cache). У Django-книзі: [Кешування в Django](https://nikoriak.dev/notes_chat_app/06_application_architecture/django_cache_full/).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/mw_02_builtin/notes_app examples/notes_api/mw_03_redis_cache/notes_app
```

```text
 .../notes_api/mw_03_redis_cache/notes_app/cache.py | 111 +++++++++++++++++++++
 .../notes_app/dependencies.py                      |  40 +++++---
 .../notes_app/main.py                              |  34 +++----
 3 files changed, 150 insertions(+), 35 deletions(-)
```

| Файл | Зміна |
|---|---|
| `cache.py` | **новий**: `get_redis`, `NoteCache`, `CachedNoteStorage` |
| `dependencies.py` | `StorageDep` → `get_cached_storage` |
| `main.py` | лише опис і команди запуску |
| `requirements.txt` | + `redis`, `fakeredis` |
| `routers/notes.py`, `storage.py`, `middleware.py` | **без змін** |

## Що спробувати { #try }

1. Без `REDIS_URL`: двічі `GET /notes` — `MISS`, потім `HIT`. Перезапусти сервер — знову `MISS` (fakeredis живе в пам'яті процесу).
2. З Docker-Redis: перезапусти лише сервер API — і перший `GET /notes` уже `HIT` (кеш пережив перезапуск API, бо живе в іншому процесі).
3. `GET /notes?search=мол` і `GET /notes?search=Мол` — скільки ключів з'явилось у Redis і чому?
4. Зміни `CACHE_TTL` на 5, зроби `GET`, зачекай 6 секунд, `redis-cli KEYS "*"`.
5. Перенеси `self.cache.invalidate()` у `create` **перед** `super().create(data)` і подумай, яку гонитву це відкриває.
6. Зроби `PATCH` нотатки, якої немає (`/notes/99`). Чи змінилась `notes:version`? Чому?

## Перевір себе { #questions }

??? question "Чому кеш — у Redis, а не в словнику Python?"
    Redis — окремий сервер, спільний для всіх процесів API і незалежний від їхніх перезапусків. Словник у кожного процесу свій, і після зміни в одному процесі решта віддавали б старі дані.

??? question "Що таке TTL і навіщо він, якщо ми й так скидаємо кеш після запису?"
    TTL — час життя ключа; після нього Redis видаляє ключ сам. Він потрібен як страховка від змін повз сховище (як «Повз API») і щоб старі версії ключів не займали пам'ять вічно.

??? question "Як один `INCR` «видаляє» тисячі збережених списків?"
    Номер версії — частина кожного ключа. Після `INCR notes:version` нові запити шукають ключі з новим номером і не знаходять старих. Старі ключі нікому не потрібні й зникнуть за TTL.

??? question "Чому `GET /notes/{id}` у цьому кроці кеш не використовує?"
    `CachedNoteStorage` перевизначає лише `list` і методи запису; `get` за id успадкований від `NoteStorage` і щоразу йде в базу. Кешуємо найчастіший і найдорожчий запит — список.

??? question "Що в Django роблять `UpdateCacheMiddleware` і `FetchFromCacheMiddleware`, і чому ми так не робимо?"
    Вони кешують **цілі HTTP-відповіді** на рівні middleware для всього сайту, на час. Про нотатки й момент їхньої зміни middleware не знає — скинути кеш одразу після `PATCH` він не вміє. Ми кешуємо в сховищі, яке знає, коли дані змінились.

## Що далі { #next }

**Точка росту.** Кеш захищає базу від частих **читань**. А що, як хтось почне **писати** — скрипт з помилкою, що створює нотатку в нескінченному циклі? Кожен `POST` — `INSERT`, `COMMIT` і скидання кешу. У [розділі 14](14_rate_limit.md) Redis знадобиться ще раз: рахувати зміни кожного клієнта і на шостій за хвилину відповідати `429`.

Документація: [redis-py](https://redis.readthedocs.io/en/stable/), [`INCR`](https://redis.io/docs/latest/commands/incr/), [`EXPIRE`](https://redis.io/docs/latest/commands/expire/), [`TTL`](https://redis.io/docs/latest/commands/ttl/), [fakeredis](https://fakeredis.readthedocs.io/en/latest/), [залежності з `yield` і `scope`](https://fastapi.tiangolo.com/uk/tutorial/dependencies/dependencies-with-yield/). Те саме в новинному агрегаторі (async) — [Кеш стрічки](../tutorials/04_middleware_redis/cache.md).
