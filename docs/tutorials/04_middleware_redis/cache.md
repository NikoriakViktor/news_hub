---
title: "Як скинути кеш у Redis після запису: версія замість KEYS"
description: "Кеш відповідей FastAPI у Redis: ключ з параметрів, TTL, заголовок X-Cache, скидання новою версією через INCR після COMMIT і робота без Redis."
---

# Як скинути кеш у Redis після запису: версія замість KEYS

**Коротко.** Найпростіше скинути весь кеш списку – додати в ключ номер версії і після запису збільшити його командою `INCR`. Старі ключі ніхто більше не прочитає, а TTL їх прибере. Роби це лише після `COMMIT`, інакше в кеш знову потраплять старі дані.

> Крок 4 · розділ 2 з 4. Код: [`news_hub/cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/cache.py), [`news_hub/api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/api.py), [`news_hub/middleware.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/news_hub/middleware.py).
> Теорія: [Частина VI. Middleware, кеш і фонові задачі](../../06_middleware_cache_jobs/README.md).

> **Що ти винесеш з цього розділу.** Ти навчишся віддавати повторні читання стрічки без бази — з кешу в Redis. Ти зрозумієш, що таке **cache-aside**, **hit** і **miss**, навіщо кожному запису в кеші **TTL** і як будувати ключ з параметрів запиту. А головне — як «забути» застарілу стрічку після запису: не видаляти ключі, а збільшити **версію** кешу, і саме **після COMMIT**. Усе це ти побачиш на справжньому Redis 7.

## Історія: стрічка, яку рахують сотні разів { #task }

Агрегатор працює. Бот і сторінка новин просять стрічку щохвилини, а кожен новий відвідувач відкриває її ще кілька разів. За годину `GET /api/news` приходить сотні разів. А новини за цю годину змінилися лише раз — під час збору.

`GET /api/news` і `/api/news/stats` читають однакові дані сотні разів, а змінюються вони лише під час збору чи редагування. Кожне читання — SQL-запит, а для `stats` ще й три `GROUP BY`.

`GROUP BY` — це SQL-групування: база рахує новини окремо для кожної категорії, мови й джерела. Сотні разів база рахує те саме й отримує той самий результат.

Очевидна думка — запам'ятати відповідь і віддавати її знову. Але тут з'являється друга проблема. Редактор додав новину вручну через `POST /api/news`. Якщо ми віддаємо запам'ятовану стрічку, нової новини в ній немає. Редактор оновлює сторінку раз, удруге — і пише: «Новина зникла».

Треба віддавати повторні читання без бази і при цьому не показувати застарілу стрічку після запису.

??? question "Подумай: ти запам'ятав відповідь `GET /api/news`. Які два питання доведеться розв'язати, щоб ця «пам'ять» не стала проблемою?"
    1. **Скільки часу вірити копії?** Копія може застаріти, навіть якщо ми про це не дізналися. Потрібна межа, після якої копія зникне сама.
    2. **Як забути копію одразу після запису?** Чекати, поки вона застаріє сама, погано: редактор хоче бачити свою новину зараз.

    Ці два питання і є вся складність кешу. Перше розв'яже TTL, друге — версія кешу.

## Ідея: довідкове бюро з картками { #cache-aside }

!!! tip "Інтерактивна схема"
    [Кеш стрічки в Redis: HIT, MISS, інвалідація, Redis недоступний](../../interactive/cache_flow.html){ target=_blank }

Уяви довідкове бюро. Люди питають у довідника одне й те саме: «Який розклад потягів на Київ?». Щоразу довідник іде в архів, шукає таблицю й переписує її. Це довго.

Розумний довідник робить інакше. Першого разу він іде в архів, а відповідь переписує на **картку** і кладе на стіл. Наступному відвідувачу він просто показує картку. Архів не потрібен.

На кожній картці він пише «дійсно до 10:01». Після цього часу картку викидають, навіть якщо ніхто не казав, що розклад змінився. А коли розклад справді змінюється, довідник не перебирає всі картки на столі. Він просто пише на дошці «видання № 2». Картки з написом «видання № 1» більше ніхто не бере.

Перекладемо це на мову кешу:

| У бюро | У кеші |
|---|---|
| архів | база даних |
| картка на столі | запис у кеші (у Redis) |
| напис на картці «що саме питали» | **ключ** кешу |
| «дійсно до 10:01» | **TTL** — час життя запису |
| картка є — показати її | **hit** («влучання») |
| картки немає — іти в архів | **miss** («промах») |
| «видання № 2» на дошці | **версія** кешу |

**Кеш** — це копія результату, яку зберігають поруч, щоб не рахувати його знову. Він завжди лише копія. Справжні дані — у базі.

**Cache-aside** («кеш збоку»): застосунок сам вирішує, коли читати кеш і коли його заповнювати.

1. Шукаємо відповідь у кеші за ключем.
2. Є (**hit**) — віддаємо, база не потрібна.
3. Немає (**miss**) — рахуємо з бази, кладемо в кеш **з TTL** і віддаємо.

«Збоку» означає, що кеш не стоїть між застосунком і базою. База про кеш нічого не знає. Застосунок сам заглядає в кеш, сам іде в базу і сам кладе результат у кеш.

??? question "Подумай: навіщо TTL, якщо ми однаково будемо «забувати» кеш після кожного запису?"
    Бо інвалідація — це код, а код може не спрацювати. Запис міг пройти в обхід API (хтось змінив базу вручну), процес міг упасти між COMMIT і інвалідацією. Без TTL така копія лишилася б назавжди.

    TTL — страховка: навіть найгірша помилка інвалідації виправиться сама за TTL секунд.

TTL обов'язковий: кеш — копія, і вона застаріває. TTL обмежує, наскільки сильно: тут 60 секунд — найбільше, на скільки стрічка може «відставати» від бази, навіть якщо інвалідація з якоїсь причини не спрацювала.

### Redis: які команди нам потрібні { #redis-commands }

Кеш ми тримаємо в **Redis**. Це окремий сервер, що зберігає в пам'яті пари «ключ → значення». Ключ — рядок, наприклад `news:version`. Значення — теж рядок (або число, яке Redis уміє збільшувати). Redis сам видаляє ключ, коли минає його TTL.

На цій сторінці нам вистачить п'яти команд:

| Команда | Що робить | Де в коді |
|---|---|---|
| `GET key` | повертає значення або «нічого» (`None` у Python) | `cache.get(key)`, читання версії |
| `SET key value EX 60` | записує значення з TTL 60 секунд | `cache.set(key, payload)` |
| `INCR key` | збільшує число на 1 і повертає нове; ключа не було — вважає, що там `0` | `cache.invalidate()` |
| `TTL key` | скільки секунд лишилося жити ключу | перевірка вручну |
| `KEYS pattern` | усі ключі за шаблоном | лише для розглядання, не в коді |

`TTL` повертає не лише секунди. Є два особливі значення. Перевіримо на Redis 7:

```python
import asyncio

from redis.asyncio import Redis


async def ttl_demo() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    await redis.set("demo:with_ex", "[...]", ex=60)
    await redis.set("demo:no_ex", "[...]")
    print("з EX:  ", await redis.ttl("demo:with_ex"))
    print("без EX:", await redis.ttl("demo:no_ex"))
    print("немає: ", await redis.ttl("demo:missing"))
    await redis.delete("demo:with_ex", "demo:no_ex")
    await redis.aclose()


asyncio.run(ttl_demo())
```

??? question "Подумай: що надрукує `TTL` для ключа без `EX` і для ключа, якого немає?"
    ```text
    з EX:   60
    без EX: -1
    немає:  -2
    ```

    `-1` — ключ є, але часу життя не має: він житиме вічно. `-2` — ключа немає зовсім. Запам'ятай `-1`: це ознака пастки, до якої ми ще повернемося ([справа 1](#forever-key)).

## Зміна 1: клієнт Redis у `lifespan` { #client }

Щоб говорити з Redis, застосунку потрібен **клієнт** — об'єкт, що тримає з'єднання з сервером Redis і відправляє йому команди. Його створюють один раз на весь час роботи сервера:

```python title="news_hub/cache.py (фрагмент)"
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")
REDIS_CONNECT_TIMEOUT = 2.0         # секунд: Redis на іншій машині не відповідає — не чекати хвилинами


def make_redis(url: str = REDIS_URL) -> "Redis":
    if url.startswith("fakeredis://"):
        import fakeredis
        return fakeredis.FakeAsyncRedis(decode_responses=True)
    return Redis.from_url(url, decode_responses=True, socket_connect_timeout=REDIS_CONNECT_TIMEOUT)


def get_redis(request: Request) -> "Redis":
    redis: Redis = request.app.state.redis
    return redis
```

```python title="news_hub/api.py (фрагмент)"
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    app.state.redis = make_redis()       # таблиці створює міграція: alembic upgrade head
    yield
    await app.state.redis.aclose()       # після зупинки — закрити з'єднання з Redis
    await engine.dispose()               # і пул з'єднань з базою
```

Рядок за рядком:

1. `REDIS_URL` — адреса Redis зі змінної середовища. `redis://localhost:6379/0` означає: сервер на цьому комп'ютері, порт 6379, база номер 0.
2. `make_redis` — створює клієнт. Якщо адреса починається з `fakeredis://`, замість справжнього сервера бере Redis у пам'яті процесу.
3. `lifespan` — код, який FastAPI виконує один раз при старті (до `yield`) і один раз при зупинці (після `yield`).
4. `app.state.redis` — клієнт лежить у стані застосунку, доступному з кожного запиту.
5. `get_redis(request)` — залежність: дістає клієнт зі стану застосунку для ендпоінта.
6. Після `yield` — закрити з'єднання з Redis і пул з'єднань з базою.

??? question "Подумай: чому не створити клієнт просто глобальною змінною модуля, `redis = Redis.from_url(...)`? Так коротше."
    Глобальну змінну важко підмінити й неможливо вчасно закрити:

    - **тести** хочуть `fakeredis`, а не справжній сервер. Залежність `get_redis` підміняється одним рядком `dependency_overrides`, глобальна змінна — ні;
    - **зупинка сервера**: у `lifespan` є місце «після `yield`», де клієнт закривається. У глобальної змінної такого місця немає, з'єднання просто обриваються.

Той самий шаблон, що й сховище в кроці 1: ресурс на весь час роботи сервера створюється в `lifespan`, лежить в `app.state`, ендпоінти отримують його через `Depends(get_redis)`. Типовий стартовий код тримає клієнт у глобальній змінній модуля — такий не підміниш у тестах і не закриєш при зупинці.

| Запис | Що означає |
|---|---|
| `redis.asyncio.Redis` | асинхронний клієнт: кожна команда — `await`, цикл подій не блокується |
| `decode_responses=True` | Redis повертає `str`, а не `bytes` |
| `Redis.from_url(...)` | клієнт тримає пул з'єднань; створити один раз, а не на кожен запит |
| `socket_connect_timeout=2.0` | Redis не відповідає — помилка за 2 с, а не очікування без кінця; що далі робить кеш — [Redis недоступний](#redis-down) |
| `fakeredis://` | `FakeAsyncRedis` — Redis у пам'яті процесу з тими самими командами; `conftest.py` ставить його в `REDIS_URL` до імпорту `news_hub` |

**Пул з'єднань** — кілька вже відкритих з'єднань з Redis, які клієнт по черзі видає командам. Відкрити з'єднання — це обмін повідомленнями мережею; робити його на кожен запит було б дорожче, ніж сама команда `GET`.

## Зміна 2: `NewsCache` { #news-cache }

Уся логіка кешу — в одному класі. Ендпоінти не знають, як влаштовані ключі й TTL. Вони лише кажуть «дай» і «поклади»:

```python title="news_hub/cache.py (фрагмент)"
class NewsCache:
    """Cache-aside: GET → є (hit) — віддати; немає (miss) — порахувати, SET з TTL, віддати.

    Redis недоступний → кожен метод поводиться як промах: key() дає ключ, get() — None, set() і
    invalidate() нічого не роблять. Один екземпляр — на один запит (Depends), а key() — завжди перший
    виклик, тож після його помилки get() і set() у цьому запиті Redis уже не чіпають.
    """

    TTL = 60                        # секунд: скільки стрічка може «відставати» від бази
    VERSION_KEY = "news:version"

    def __init__(self, redis: "Redis") -> None:
        self._redis = redis
        self.available = True

    def _down(self, action: str, error: RedisError) -> None:
        self.available = False
        logger.warning("кеш: Redis недоступний (%s), працюємо без кешу: %s", action, error)

    async def key(self, name: str, params: dict[str, Any]) -> str:
        version = "0"
        try:
            version = _text(await self._redis.get(self.VERSION_KEY)) or "0"
        except RedisError as error:
            self._down("версія", error)
        digest = hashlib.sha1(json.dumps(params, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
        return f"news:v{version}:{name}:{digest}"

    async def get(self, key: str) -> str | None:
        if not self.available:
            return None
        try:
            return _text(await self._redis.get(key))
        except RedisError as error:
            self._down("GET", error)
            return None

    async def set(self, key: str, payload: str) -> None:
        if not self.available:
            return
        try:
            await self._redis.set(key, payload, ex=self.TTL)
        except RedisError as error:
            self._down("SET", error)

    async def invalidate(self) -> int | None:
        """Нова версія — усі старі ключі кешу більше не читаються. None — Redis недоступний."""
        try:
            version: int = await self._redis.incr(self.VERSION_KEY)
        except RedisError as error:
            self._down("інвалідація", error)
            return None
        return version
```

Метод за методом:

- `key(name, params)` — будує ключ. Спершу читає поточну версію (`GET news:version`; ключа ще немає — `"0"`). Потім перетворює параметри на JSON і бере від нього **хеш** SHA-1.
- `get(key)` — читає готову відповідь або `None`.
- `set(key, payload)` — кладе відповідь **з TTL** 60 с (`ex=self.TTL` — це `EX 60` з таблиці команд).
- `invalidate()` — `INCR news:version`: нова версія.
- `except RedisError` у кожному методі й прапорець `available` — кеш без Redis стає промахом, а не `500`. Навіщо й що при цьому бачить клієнт — у розділі [Redis недоступний](#redis-down).

**Хеш** — короткий «відбиток» даних: з однакового тексту завжди виходить той самий хеш, з різного — різний. Ми беремо перші 12 символів, щоб ключ був коротким. `_text` — дрібна допоміжна функція: перетворює `bytes` на `str`, якщо Redis раптом повернув байти.

??? question "Подумай: навіщо `sort_keys=True` у `json.dumps`? Параметри однакові — хіба ключ може відрізнятися?"
    Може. `json.dumps({"lang": "uk", "limit": 3})` і `json.dumps({"limit": 3, "lang": "uk"})` дають **різні** рядки, бо порядок полів у словнику різний. Різні рядки — різні хеші — два записи в кеші для одного й того самого запиту.

    `sort_keys=True` сортує поля за назвою перед перетворенням. Тоді порядок, у якому прийшли параметри, не має значення.

Ключ має вигляд `news:v1:list:c2e167a04a88`:

| Частина | Звідки | Навіщо |
|---|---|---|
| `news:` | префікс | усі ключі кешу новин в одному «просторі імен» |
| `v1` | значення `news:version` (немає ключа — `0`) | [інвалідація](#invalidation) без видалення ключів |
| `list` / `stats` | який ендпоінт | різні відповіді — різні ключі |
| `c2e167a04a88` | перші 12 символів SHA-1 від параметрів у JSON | різні фільтри — різні записи; `sort_keys=True` — порядок параметрів не має значення |

Перевіримо, які ключі будує `NewsCache`. Параметри — ті самі, що передає `list_news` для `?lang=uk&limit=3` (решта — значення за замовчуванням). Redis — `fakeredis`, запуск з папки кроку:

```python
import asyncio

import fakeredis

from news_hub.cache import NewsCache


async def keys() -> None:
    cache = NewsCache(fakeredis.FakeAsyncRedis(decode_responses=True))
    params = {"skip": 0, "limit": 3, "category": "", "source": "", "lang": "uk"}
    print(await cache.key("list", params))
    print(await cache.key("list", dict(reversed(params.items()))))
    print(await cache.key("list", {**params, "lang": "ru"}))
    print(await cache.key("stats", {}))
    print("invalidate →", await cache.invalidate())
    print(await cache.key("list", params))


asyncio.run(keys())
```

??? question "Подумай: які з шести рядків будуть однаковими? І що зміниться в ключі після `invalidate()`?"
    ```text
    news:v0:list:f0f06916a656
    news:v0:list:f0f06916a656
    news:v0:list:c2e167a04a88
    news:v0:stats:bf21a9e8fbc5
    invalidate → 1
    news:v1:list:f0f06916a656
    ```

    - Перші два однакові: параметри ті самі, лише в іншому порядку. Це зробив `sort_keys=True`.
    - `lang=ru` — інший хеш: інший фільтр, інший запис.
    - Версії ще немає, тому `v0`. Після `invalidate()` версія стала `1`, і ключ для **тих самих** параметрів тепер інший: `v1`. Хеш при цьому не змінився.

    Отже, ключ з прикладу вище, `c2e167a04a88`, — це стрічка `lang=ru`, а стрічка `lang=uk` — `f0f06916a656`.

## Зміна 3: кеш у `list_news` { #endpoint }

Тепер вбудуємо cache-aside в ендпоінт. Ось що змінилось порівняно з кроком 3:

```diff title="news_hub/api.py: GET /api/news, крок 3 → крок 4"
-) -> list[NewsRow]:
-    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`."""
-    return await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+) -> Response:
+    """Новини з фільтрами й пагінацією: `?lang=uk&limit=5`. Відповідь кешується в Redis на 60 с."""
+    key = await cache.key("list", {"skip": skip, "limit": limit, "category": category,
+                                   "source": source, "lang": lang or ""})
+    if (cached := await cache.get(key)) is not None:
+        return cached_json(cached, "HIT")                       # база не потрібна
+    rows = await repo.find(skip=skip, limit=limit, category=category, source=source, lang=lang or "")
+    payload = NEWS_LIST.dump_json([NewsOut.model_validate(row) for row in rows]).decode()
+    await cache.set(key, payload)
+    return cached_json(payload, "MISS")
```

Це рівно три кроки cache-aside: ключ → `get` (hit — віддати) → база, `set`, віддати. Допоміжні частини:

```python title="news_hub/api.py (фрагмент)"
NEWS_LIST = TypeAdapter(list[NewsOut])


def cached_json(payload: str | bytes, state: str) -> Response:
    return Response(content=payload, media_type="application/json", headers={"X-Cache": state})


def get_cache(redis: RedisDep) -> NewsCache:
    return NewsCache(redis)


CacheDep = Annotated[NewsCache, Depends(get_cache)]
```

??? question "Подумай: що саме покласти в Redis — список об'єктів `NewsRow` чи щось інше?"
    Redis зберігає рядки, а не об'єкти Python. До того ж `NewsRow` прив'язаний до сесії бази, яка закриється разом із запитом. Тому в кеш кладуть **готовий JSON** — рівно те, що піде клієнту. При hit цей рядок віддають без жодної обробки.

- **У кеші — готовий JSON.** Redis зберігає рядки, а об'єкти `NewsRow` прив'язані до сесії й не серіалізуються. При hit рядок віддається як є: ні бази, ні Pydantic.
- **Ендпоінт повертає `Response` сам**, тому FastAPI не перетворює результат через `response_model`. `response_model=list[NewsOut]` лишився в декораторі для схеми в `/docs`; форму JSON задає `NEWS_LIST.dump_json(...)` — `TypeAdapter` для списку моделей.
- **`X-Cache: HIT | MISS`** — заголовок для людей і тестів: видно, звідки відповідь.
- `news_stats` змінено так само, ключ — `cache.key("stats", {})`.

**Серіалізація** — перетворення об'єкта на рядок (тут — на JSON). `TypeAdapter` — інструмент Pydantic, який уміє перевіряти й серіалізувати не лише модель, а будь-який тип, наприклад `list[NewsOut]`.

Покроково — запит `GET /api/news?lang=uk&limit=3` після збору знімка (версія — `1`). Ключ на схемі — з запуску вище:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph K1 ["1. ключ з параметрів"]
        direction LR
        p1["skip=0, limit=3,<br>lang=uk, …"] --> p2["GET news:version<br>→ 1"] --> p3["news:v1:list:<br>f0f06916a656"]
    end
    subgraph K2 ["2. cache.get(key)"]
        direction LR
        g1{"є в Redis?"}
    end
    subgraph K3 ["3a. hit"]
        direction LR
        h1["рядок JSON з Redis"] --> h2["200, X-Cache: HIT<br>база не потрібна"]
    end
    subgraph K4 ["3b. miss"]
        direction LR
        m1["repo.find(...)<br>SELECT"] --> m2["NEWS_LIST.dump_json"] --> m3["SET key, EX 60"] --> m4["200, X-Cache: MISS"]
    end
    K1 --> K2
    K2 -- так --> K3
    K2 -- ні --> K4

    class p1,p2,m1,m2,m3 step
    class p3,g1 decision
    class h1,h2 success
    class m4 warning
```

## Результат: MISS, потім HIT { #result }

Сервер кроку з Redis 7, база й кеш порожні. Зберемо знімок, тричі попросимо ту саму стрічку, потім іншу і ту саму з іншим порядком параметрів:

```python
api.post("/api/scrape", json={"source": "snapshot"})            # 168 новин у базі
for attempt in (1, 2, 3):
    response = api.get("/api/news", params={"lang": "uk", "limit": 3})
    print(attempt, response.headers["X-Cache"], len(response.json()), "новини")
print("інші параметри:", api.get("/api/news", params={"lang": "ru", "limit": 3}).headers["X-Cache"])
print("порядок параметрів:", api.get("/api/news?limit=3&lang=uk").headers["X-Cache"])
```

??? question "Подумай: яке значення `X-Cache` буде в кожному з п'яти рядків?"
    ```text
    1 MISS 3 новини
    2 HIT 3 новини
    3 HIT 3 новини
    інші параметри: MISS
    порядок параметрів: HIT
    ```

    Перший запит не знайшов запису й пішов у базу (MISS). Другий і третій отримали готовий JSON з Redis (HIT). `lang=ru` — інший ключ, отже MISS.

`?limit=3&lang=uk` — той самий запис, що й `?lang=uk&limit=3`: ключ будується з параметрів функції, а не з рядка URL.

Що лежить у Redis:

```python
import asyncio

from redis.asyncio import Redis


async def show_cache_keys() -> None:
    redis = Redis.from_url("redis://localhost:6379/0", decode_responses=True)
    print("news:version =", await redis.get("news:version"))
    for key in sorted(await redis.keys("news:v[0-9]*")):
        print(key, "TTL", await redis.ttl(key), "с")
    await redis.aclose()


asyncio.run(show_cache_keys())
```

??? question "Подумай: ми ще нічого не редагували. Яким буде `news:version` — `None`, `0` чи `1`?"
    ```text
    news:version = 1
    news:v1:list:c2e167a04a88 TTL 60 с
    news:v1:list:f0f06916a656 TTL 60 с
    ```

    `1`. Збір знімка — теж запис у базу, і він збільшив версію.

- Версія вже `1`, а не `0`: перший `POST /api/scrape` був записом і збільшив її.
- Два ключі — два набори параметрів (`uk` і `ru`).

!!! warning "`KEYS` — лише для розглядання"
    `KEYS` перебирає **всі** ключі бази й на цей час блокує Redis для всіх клієнтів. На кількох ключах це непомітно, на мільйонах — сервер стоїть. У коді застосунку `KEYS` немає; для обходу ключів у продакшені є `SCAN`.

## Інвалідація: версія кешу { #invalidation }

**Інвалідація** — це «визнати кеш недійсним». Після запису кеш має «забути» стару стрічку.

??? question "Подумай: найпростіше — знайти всі ключі `news:*` і видалити їх. Що з цим не так?"
    Дві проблеми:

    1. **Повільно.** Щоб знайти ключі за шаблоном, Redis має перебрати всі ключі (`KEYS`), і на цей час він зайнятий лише цим.
    2. **Не атомарно.** «Знайти» і «видалити» — окремі кроки. Поки ми видаляємо, паралельний запит уже кладе нові ключі зі старими даними.

Можна видаляти ключі за шаблоном (`KEYS news:*` → `DEL`), але це повільно (див. вище) і не атомарно: поки видаляємо, хтось уже кладе нові.

Натомість ключ містить **версію**. Запис → `INCR news:version` → нові запити будують ключі `news:v2:…`, старі `news:v1:…` просто ніхто не читає, а TTL їх прибирає. Одна команда, жодного перебору ключів.

Це те саме «видання № 2» з бюро. Ми не викидаємо старі картки — ми змінюємо номер видання, і старі картки стають непотрібними самі. А TTL згодом прибере їх зі столу.

**Атомарна** операція — така, що виконується цілком, і ніхто не може вклинитися посередині. `INCR` — одна команда Redis, тому вона атомарна: два одночасні `INCR` дадуть `2` і `3`, а не двічі `2`.

## Коли збільшувати версію: після COMMIT { #commit }

Тепер найтонше місце сторінки. Версію треба збільшити після запису. Але **коли саме** після?

??? question "Подумай: інтуїтивно — збільшити версію в самому ендпоінті `POST /api/news`, одразу після `repo.create`. Згадай з кроку 3, коли відбувається COMMIT. Що може піти не так?"
    COMMIT робить `get_db` **після** ендпоінта. Отже, версія збільшиться, коли новина ще не видна іншим. Якщо саме в цей момент прийде паралельний `GET`, він:

    1. побудує ключ з **новою** версією (`v2`) — там порожньо, miss;
    2. прочитає з бази **стару** стрічку — COMMIT ще не відбувся;
    3. покладе стару стрічку під **новий** ключ на 60 секунд.

    Інвалідація відбулася, але кеш однаково застарілий. І ніхто не збільшить версію вдруге.

Інтуїтивно — в ендпоінті, одразу після запису. Проблема: COMMIT робить `get_db` **після** ендпоінта (крок 3). Між «версія +1» і COMMIT паралельний `GET` встигне прочитати з бази ще **старі** дані й покласти їх у кеш під **новою** версією — і 60 секунд усі отримуватимуть застарілу стрічку:

```mermaid
sequenceDiagram
    participant W as POST /api/news
    participant R as GET /api/news
    participant C as Redis
    participant DB as База

    Note over W,DB: погано: версія в ендпоінті, до COMMIT
    W->>DB: INSERT (ще не видно іншим)
    W->>C: INCR news:version → 2
    R->>C: GET news:v2:list → miss
    R->>DB: SELECT → стара стрічка
    R->>C: SET news:v2:list = стара стрічка, 60 с
    W->>DB: COMMIT
    Note over W,DB: добре: версія в middleware, після COMMIT
    W->>DB: INSERT
    W->>DB: COMMIT (get_db, scope=function)
    W->>C: INCR news:version → 3 (invalidate_cache)
    R->>C: GET news:v3:list → miss
    R->>DB: SELECT → нова стрічка
```

Таку ситуацію називають **гонитвою** (race condition): результат залежить від того, котрий з двох паралельних запитів устигне першим. Її важко зловити тестом: вона трапляється лише тоді, коли запити збігаються в часі до мілісекунд. Тому її відсікають порядком дій, а не перевіркою.

Тому версію збільшує middleware: він отримує відповідь, коли COMMIT уже відбувся.

Чому саме middleware? З [попереднього розділу](middleware.md) ти знаєш: middleware обгортає весь запит. Рядок після `await call_next(request)` виконується, коли ендпоінт і всі його залежності вже відпрацювали. А `Depends(get_db, scope="function")` з кроку 3 гарантує, що COMMIT — частина цієї роботи, тобто він уже позаду.

```python title="news_hub/middleware.py (фрагмент)"
WRITE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}


async def invalidate_cache(request: Request, call_next: CallNext) -> Response:
    """Після успішного запису — нова версія кешу.

    Чому тут, а не в ендпоінті: COMMIT робить get_db (крок 3) уже ПІСЛЯ ендпоінта. Інвалідація в
    ендпоінті йшла б до COMMIT, і паралельний GET встиг би закешувати старі дані під новою версією.
    Middleware отримує відповідь, коли COMMIT уже відбувся (scope="function").
    """
    response = await call_next(request)
    path = request.url.path
    if (request.method in WRITE_METHODS and response.status_code < 400
            and (path.startswith("/api/news") or path == "/api/scrape")):
        await NewsCache(get_redis(request)).invalidate()
    return response
```

Умова — три перевірки разом:

| Перевірка | Чому |
|---|---|
| метод — `POST`, `PATCH`, `PUT` чи `DELETE` | `GET` нічого не змінює |
| `status_code < 400` | `409` (такий `url` уже є) чи `422` (невалідне тіло) — запису не було, кеш не чіпаємо |
| шлях `/api/news…` або рівно `/api/scrape` | `POST /api/scrape/jobs` відповідає ще до збору — версію збільшить сама [фонова задача](background_jobs.md) після свого COMMIT |

??? question "Подумай: а якщо гонитва піде в інший бік? Паралельний `GET` прочитав версію `1`, потім запис закомітився і версія стала `2`, а `GET` записав старі дані під `news:v1:…`. Це проблема?"
    Ні. Старі дані лягли під стару версію, а її вже ніхто не читає: усі нові запити будують ключі `v2`. Цей запис просто пролежить до кінця TTL.

    Саме тому версію читають **до** читання бази: застарілий запис може лягти лише під стару версію.

А якщо паралельний `GET` прочитав версію `1`, потім запис закомітився і версія стала `2`, а `GET` записав старі дані під `news:v1:…`? Нічого страшного: ключі `v1` вже ніхто не читає.

## Результат: запис скидає кеш, `409` — ні { #invalidation-result }

Перевіримо на тому самому сервері: два читання статистики, створення новини, читання, спроба створити її вдруге (`409`), читання:

```python
print("до:   ", api.get("/api/news/stats").headers["X-Cache"], api.get("/api/news/stats").headers["X-Cache"])
created = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                      "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
stats = api.get("/api/news/stats")
print("після:", created.status_code, stats.headers["X-Cache"], "total =", stats.json()["total"])
again = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                    "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("409:  ", again.status_code, api.get("/api/news/stats").headers["X-Cache"])
```

??? question "Подумай: що покаже `X-Cache` після `201`? А після `409`?"
    ```text
    до:    MISS HIT
    після: 201 MISS total = 169
    409:   409 HIT
    ```

    Після `201` — MISS: версія збільшилася, і статистику порахували заново (`total = 169`, з новою новиною). Після `409` — HIT: запису не було, умова `status_code < 400` не виконалась, версія та сама.

І ключі після цього (`show_cache_keys()` ще раз):

```text
news:version = 2
news:v1:list:c2e167a04a88 TTL 60 с
news:v1:list:f0f06916a656 TTL 60 с
news:v1:stats:bf21a9e8fbc5 TTL 60 с
news:v2:stats:bf21a9e8fbc5 TTL 60 с
```

Старі ключі `v1` ще лежать, але їх ніхто не прочитає; за хвилину TTL їх прибере. Ключ `stats` з тими самими параметрами в обох версіях має однаковий хеш — відрізняє їх лише версія.

Усі результати цієї сторінки повторно перевірено 2026-12-10 на Redis 7, FastAPI 0.166 і redis-py 8.2: вивід збігся рядок у рядок.

Те саме перевіряють тести `test_cache_miss_then_hit`, `test_write_invalidates_cache` і `test_failed_write_keeps_cache` у [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py).

## Redis недоступний: промах, а не `500` { #redis-down }

Кеш — **копія** даних, які вже є в базі. Отже, без Redis стрічку однаково можна віддати: повільніше, але правильно. Redis — прискорення, а не джерело правди, тому його збій не має ставати збоєм API.

??? question "Подумай: Redis не відповідає. Що має статися з `GET /api/news` і з `POST /api/news`, який уже зробив COMMIT?"
    `GET` — піти в базу й віддати `200`, ніби це промах кешу. `POST` — відповісти `201`: новина вже в базі, і клієнт має про це дізнатися. Невдала інвалідація нічого не псує: поки Redis лежить, кеш ніхто не читає, а коли повернеться — старі ключі проживуть не довше за TTL.

Тому `NewsCache` ловить `RedisError` (базовий клас усіх помилок redis-py: `ConnectionError`, `TimeoutError`…):

| Метод | Redis недоступний | Наслідок |
|---|---|---|
| `key()` | версія `0`, ключ однаково будується | ендпоінт не знає про збій |
| `get()` | `None` | промах → база |
| `set()` | нічого | відповідь іде клієнту без запису в кеш |
| `invalidate()` | `None` | запис уже закомічено; старі ключі зникнуть за TTL |

Прапорець `available` вимикає Redis до кінця запиту: `NewsCache` створюється на кожен запит (`Depends(get_cache)`), `key()` у ньому — завжди перший виклик, і після його помилки `get` і `set` уже не чекають ще двох тайм-аутів. У журнал іде `WARNING` — збій видно в логах і на `/health/ready` ([крок 10](../10_docker/health_shutdown.md)), а не у відповідях читачам.

Перевіримо на справжньому сервері кроку: база — SQLite-файл після `alembic upgrade head`, `REDIS_URL=redis://127.0.0.1:6399/0` — порт, на якому нічого не слухає:

```python
print("scrape:", api.post("/api/scrape", json={"source": "snapshot"}).status_code)
for attempt in (1, 2):
    response = api.get("/api/news", params={"lang": "uk", "limit": 3})
    print(attempt, response.status_code, response.headers["X-Cache"], len(response.json()), "новини")
created = api.post("/api/news", json={"title": "НБУ залишив облікову ставку без змін",
                                      "url": "https://www.rbc.ua/ukr/news/nbu-rate-778.html"})
print("створено:", created.status_code, "count =", api.get("/api/news/count").json()["count"])
```

??? question "Подумай: що надрукує клієнт? І що з'явиться в журналі сервера?"
    ```text
    scrape: 200
    1 200 MISS 3 новини
    2 200 MISS 3 новини
    створено: 201 count = 169
    ```

    Журнал сервера:

    ```text
    WARNING news_hub: rate limit scrape: Redis недоступний (Error 111 connecting to 127.0.0.1:6399. Connection refused.) — запит пропущено без ліміту
    WARNING news_hub: кеш: Redis недоступний (інвалідація), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: b5bb359f POST /api/scrape → 200 42.1 ms
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: f31cfcb0 GET /api/news → 200 4.0 ms
    WARNING news_hub: кеш: Redis недоступний (версія), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: 0a28a6aa GET /api/news → 200 2.3 ms
    WARNING news_hub: кеш: Redis недоступний (інвалідація), працюємо без кешу: Error 111 connecting to 127.0.0.1:6399. Connection refused.
    INFO news_hub: a96c2d8c POST /api/news → 201 13.2 ms
    INFO news_hub: 45533308 GET /api/news/count → 200 1.8 ms
    ```

    Обидва читання — `MISS` з бази, жодного HIT: кешу немає. `POST /api/news` — `201`, новина в базі (`count = 169`). Кеш попереджає один раз на запит: після першої помилки `NewsCache` Redis не чіпає. У `POST /api/scrape` попереджень два, бо перше — від ліміту запитів. Чому `POST /api/scrape` пройшов без ліміту — [наступний розділ](rate_limit.md#redis-down).

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph D1 ["1. cache.key: версія"]
        direction LR
        d1["GET news:version"] --> d2["ConnectionError"] --> d3["WARNING у журнал<br>available = False"]
    end
    subgraph D2 ["2. cache.get: Redis не чіпаємо"]
        direction LR
        g1["available = False"] --> g2["None — промах"]
    end
    subgraph D3 ["3. база"]
        direction LR
        b1["repo.find(...)<br>SELECT"] --> b2["cache.set — пропуск"]
    end
    subgraph D4 ["4. відповідь"]
        direction LR
        r1["200, X-Cache: MISS<br>3 новини з бази"]
    end
    D1 --> D2 --> D3 --> D4

    class d1,b1 step
    class d2 error
    class d3,g1,b2 warning
    class g2 decision
    class r1 success
```

Те саме перевіряють тести `test_redis_down_feed_comes_from_db`, `test_redis_down_write_succeeds`, `test_cache_works_again_when_redis_is_back` і `test_news_cache_each_call_degrades_to_miss` у [`tests/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/04_middleware_redis/tests/test_redis.py): у них Redis «падає» через `fakeredis.FakeServer` з `connected = False` — кожна команда дає `ConnectionError`.

## Що кешувати, а що ні { #what-to-cache }

Кеш не безкоштовний. Кожен запис займає пам'ять Redis, і кожен може бути застарілим. Тому кешують лише те, що читають часто і що дорого рахувати.

??? question "Подумай: чому б не кешувати й пошук `/api/news/search?q=...`? Його ж теж читають."
    Бо `q` — довільний текст. Кожен новий пошуковий запит дасть новий ключ, і майже кожен буде miss. Кеш заповниться записами, які ніхто не прочитає вдруге, а виграшу не буде.

    Кешувати варто те, де **багато однакових** запитів.

| Кешуємо | Не кешуємо |
|---|---|
| `GET /api/news` — читають найчастіше | `/api/news/search` — довільний `q`, ключів стане стільки ж, скільки запитів |
| `/api/news/stats` — три `GROUP BY` | `/api/news/count` — один дешевий `COUNT` |
| | відповіді з помилками (`404`, `422`): новина, створена за секунду, 60 с виглядала б відсутньою |

## Пастки { #mistakes }

Кожна пастка тут — порушене правило з цієї сторінки. Спробуй передбачити наслідок.

### Справа 1: кеш, який не забувається ніколи { #forever-key }

Хтось переписав `NewsCache.set` «простіше»: `await self._redis.set(key, payload)`. Без `ex=self.TTL`.

??? question "Подумай: інвалідація версією працює. Що станеться з записами кешу?"
    Кожен запис стане вічним: `TTL` для нього — `-1` (ти бачив це [вище](#redis-commands)). Версія робить старі ключі непотрібними, але **прибирає** їх саме TTL. Без нього ключі `v1`, `v2`, `v3`… накопичуються, і пам'ять Redis лише росте.

    А якщо інвалідація колись не спрацює, застаріла стрічка лишиться назавжди.

    **Правило:** кожному запису в кеші — TTL.

### Справа 2: інвалідація в ендпоінті { #invalidate-in-endpoint }

Хтось вирішив, що middleware тут зайвий, і переніс `await cache.invalidate()` у `create_news`, одразу після `repo.create(item)`.

??? question "Подумай: тести зелені. Чому користувачі однаково інколи бачать стрічку без нової новини цілу хвилину?"
    Це гонитва з розділу [«Коли збільшувати версію»](#commit). Версія зростає до COMMIT. Паралельний `GET` у цей проміжок кладе **стару** стрічку під **нову** версію, і вона живе весь TTL. Тести цього не бачать: у них запити йдуть по черзі, а не одночасно.

    **Правило:** версію збільшують після COMMIT — у middleware, що бачить уже готову відповідь.

### Справа 3: «видалимо все за шаблоном» { #keys-del }

Замість версії інвалідацію зробили так: `KEYS news:*`, потім `DEL` для кожного знайденого ключа.

??? question "Подумай: на тестах із десятьма ключами все швидко. Що буде в продакшені з мільйоном ключів?"
    `KEYS` перебирає всі ключі, і поки він працює, Redis не відповідає **нікому**: ні кешу, ні rate limit, ні статусам задач. До того ж між `KEYS` і `DEL` паралельний запит встигне покласти новий запис зі старими даними.

    **Правило:** скидай кеш новою версією (`INCR`), а не видаленням ключів.

### Справа 4: кеш для пошуку { #search-cache }

Хтось вирішив «прискорити все» і додав той самий cache-aside у `GET /api/news/search`.

??? question "Подумай: скільки з цих записів буде прочитано вдруге?"
    Майже жоден. Пошукові запити рідко повторюються слово в слово: «нбу», «НБУ ставка», «ставка нбу» — три різні ключі. Кожен запит — miss, плюс зайвий `SET` у Redis. Пам'ять зайнята, а база працює так само, як без кешу.

    **Правило:** кешуй те, що читають часто й однаково, і що дорого рахувати.

### Справа 5: кеш як умова роботи { #cache-as-dependency }

`NewsCache` без `except RedisError`: Redis перезапускається на хвилину — і `GET /api/news` відповідає `500`, а `POST /api/news` закомітив новину, але теж повернув `500`, бо `INCR` після COMMIT упав. Клієнт повторює запит і отримує `409`.

**Правило:** помилка Redis у кеші — промах (`WARNING` у журнал), а не помилка запиту ([Redis недоступний](#redis-down)).

### Усі пастки разом { #mistakes-summary }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| `SET` без `EX` | запис вічний (`TTL = -1`), пам'ять Redis росте | `set(key, payload, ex=TTL)` |
| `INCR news:version` в ендпоінті | гонитва: стара стрічка під новою версією на весь TTL | інвалідація в middleware, після COMMIT |
| `KEYS` + `DEL` для інвалідації | Redis блокується; не атомарно | версія в ключі, `INCR` |
| кеш для довільного пошуку | майже всі запити — miss, пам'ять зайнята | кешувати часті однакові читання |
| кеш без `except RedisError` | Redis лежить → `500`, хоча база працює; `POST` закомітив, а відповів `500` | `RedisError` → промах і `WARNING` |
| клієнт Redis у глобальній змінній | не підміниш у тестах, не закриєш при зупинці | `lifespan` + `app.state` + `Depends(get_redis)` |

## Підсумок і правило { #rule }

1. **Cache-aside:** спершу кеш; є (hit) — віддати; немає (miss) — база, покласти в кеш з TTL, віддати.
2. **У кеші — готова відповідь (JSON)**, а ключ будується з параметрів запиту (`sort_keys=True` — порядок не важить).
3. **TTL — страховка:** навіть якщо інвалідація не спрацює, копія застаріє не більше ніж на TTL.
4. **Інвалідація — нова версія** (`INCR news:version`), а не видалення ключів. Старі ключі ніхто не читає, TTL їх прибирає.
5. **Версію збільшують після COMMIT** і лише для успішних записів — тому це робить middleware.
6. **Redis недоступний — промах, а не `500`:** кеш прискорює, але дані віддає база.

!!! tip "Правило"
    Кешуй готову відповідь (JSON), ключ будуй з параметрів запиту, кожному запису давай TTL. Скидай кеш **новою версією** (`INCR`), а не видаленням ключів, і лише **після COMMIT** успішного запису.

## Перевір себе { #questions }

1. Клієнт двічі поспіль просить `GET /api/news?limit=3&lang=uk`, а потім `GET /api/news?lang=uk&limit=3`. Скільки разів сервер піде в базу?
2. Чому `POST /api/news` з відповіддю `409` не змінює версію кешу?
3. Процес упав одразу після COMMIT, і `INCR news:version` не виконався. Як довго користувачі можуть бачити стару стрічку?
4. Чому ключ кешу будують з параметрів функції, а не з рядка URL?
5. Чому middleware не збільшує версію для `POST /api/scrape/jobs`?

??? success "Відповіді"

    1. Один раз: перший запит — MISS, решта — HIT. Порядок параметрів не важить: ключ будується з параметрів функції через `sort_keys=True`.
    2. Бо запису не було: умова `status_code < 400` у `invalidate_cache` не виконується, і кеш лишається дійсним.
    3. Не довше за TTL — 60 секунд. Потім записи зникнуть, і наступне читання піде в базу.
    4. У рядку URL ті самі параметри можуть іти в різному порядку (`?limit=3&lang=uk` і `?lang=uk&limit=3`) або бути пропущеними. Параметри функції вже мають значення за замовчуванням і завжди однаковий вигляд.
    5. Бо він відповідає `202` ще до збору: на момент відповіді в базі нічого не змінилось. Версію збільшує сама фонова задача після свого COMMIT ([Фоновий збір](background_jobs.md#run-job)).

## Що далі { #next }

Повторні читання тепер не доходять до бази. Але є запит, який кеш не врятує: `POST /api/scrape`. Він щоразу завантажує сім сторінок чужого сайту, і ніщо не заважає смикати його в циклі. Наступний розділ — як обмежити частоту таких запитів.

**Далі:** [FastAPI rate limit middleware: Redis INCR і EXPIRE](rate_limit.md).

Стратегії кешування, їхні межі й інші способи інвалідації — у [Частині VI: кешування](../../06_middleware_cache_jobs/caching.md).

**Офіційна документація:** [redis-py](https://redis.io/docs/latest/develop/clients/redis-py/) — клієнт для Python; [Redis: EXPIRE](https://redis.io/docs/latest/commands/expire/) — час життя ключа.
