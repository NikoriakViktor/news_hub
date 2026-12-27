---
title: "Rate limiting у FastAPI: ліміт запитів і помилка 429"
description: "Як обмежити кількість запитів у FastAPI: лічильник у Redis, відповідь 429 Too Many Requests, заголовок Retry-After і одна залежність на весь роутер."
---

# Rate limiting у FastAPI: ліміт запитів і помилка 429 { #rate-limit }

**Коротко.** Rate limiting обмежує, скільки запитів клієнт може зробити за певний час. У FastAPI це зручно зробити залежністю на весь роутер: лічильник у Redis росте з кожною зміною, а після межі сервер відповідає `429 Too Many Requests` із заголовком `Retry-After`.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 14 з 24 · [← 13. Redis: кеш](13_cache.md) · [15. JWT: вхід і паролі →](15_auth.md)
> Код: [`mw_04_rate_limit/notes_app/rate_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/notes_app/rate_limit.py), [`mw_04_rate_limit/notes_app/main.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/notes_app/main.py), [тести кроку](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/mw_04_rate_limit/tests/test_main.py).
> Теорія: [Rate limiting](../06_middleware_cache_jobs/rate_limiting.md), [алгоритми](../06_middleware_cache_jobs/rate_limiting.md#algorithms), [атомарність у Redis](../06_middleware_cache_jobs/rate_limiting.md#atomic), [відповідь `429`](../06_middleware_cache_jobs/rate_limiting.md#response).

> **Що ти винесеш з цього розділу.** Ти обмежиш кількість змін нотаток від одного клієнта: п'ять за хвилину, шоста — `429 Too Many Requests` із заголовком `Retry-After`. Лічильник житиме в Redis, а три команди `INCR`, `EXPIRE … NX`, `TTL` підуть однією транзакцією — і ти зрозумієш, чому окремо їх слати не можна. Ти навчишся підключати залежність до **всіх** ендпоінтів роутера, не чіпаючи сам роутер, і поясниш, чому тут залежність краща за middleware. Наприкінці — слабке місце «фіксованого вікна» і як те саме роблять у Django REST framework.

## Де ми зараз { #where }

Після [розділу 13](13_cache.md) у проєкті є Redis: список нотаток кешується, а кожна зміна скидає кеш. Навколо кожного запиту — middleware з [розділу 12](12_middleware.md): номер запиту і час обробки.

## Історія: тисяча нотаток за хвилину { #story }

Понеділок, ранок. Дмитро відкриває `GET /notes?limit=100` і бачить сотню нотаток «test», «test», «test»… У консолі — `POST /notes` кожні кілька мілісекунд.

Тарас перепрошує: у новій версії застосунку кнопка «Зберегти» при поганому інтернеті повторювала запит у циклі — без паузи. Кілька тестових телефонів за ніч створили тисячі нотаток. Кожен `POST` — це `INSERT`, `COMMIT` і скидання кешу, тож і кеш з розділу 13 перестав допомагати: його скидали частіше, ніж він встигав знадобитись.

??? question "Подумай: Тарас виправить свій застосунок. Чому Дмитрові все одно треба захищатись на сервері?"
    Бо сервер не може покладатися на чесність і безпомилковість **кожного** клієнта. Помилка в іншій версії застосунку, чийсь скрипт, навмисна атака — результат той самий: один клієнт займає сервер і базу для всіх. Захист має бути там, куди приходять усі запити, — на сервері.

## Ідея: турнікет з лічильником { #idea }

У басейні на вході турнікет: один абонемент — не більше п'яти проходів за годину. Турнікет записує, скільки разів ти пройшов з початку цієї години. Шостий раз — червоне світло і табличка «наступний прохід через 23 хв». О новій годині лічильник починається з нуля.

- **Абонемент** — адреса клієнта (IP).
- **Година** — вікно (`RATE_WINDOW`, 60 с).
- **П'ять проходів** — ліміт (`RATE_LIMIT`).
- **Табличка «через 23 хв»** — заголовок `Retry-After`.

Це **фіксоване вікно** — найпростіший алгоритм rate limit.

## Теорія: фіксоване вікно в Redis { #theory }

На кожну зміну від клієнта — лічильник у Redis:

```text
rate:write:127.0.0.1  →  1, 2, 3 …   (TTL 60 с; ключ зник — нове вікно, лічба з нуля)
```

Три команди:

| Команда | Що робить |
|---|---|
| `INCR key` | +1; якщо ключа не було — створює зі значенням 1 |
| `EXPIRE key 60 NX` | задає TTL 60 с — **лише якщо TTL ще немає** (`NX`) |
| `TTL key` | скільки секунд до кінця вікна → `Retry-After` |

`NX` важливий: без нього кожен запит **продовжував** би вікно ще на 60 секунд, і клієнт, який стукає безперервно, ніколи б не дочекався нового вікна.

### Чому разом: транзакція `MULTI … EXEC` { #atomic }

Простіше було б так:

```python
count = redis.incr(key)
if count == 1:
    redis.expire(key, 60)        # TTL лише новому ключу
```

??? question "Подумай: що станеться, якщо сервер упаде (або з'єднання з Redis обірветься) рівно між `incr` і `expire`?"
    Ключ уже існує зі значенням 1, але **без TTL**. Він ніколи не зникне. Наступні запити побачать `count == 2, 3, …` — умова `count == 1` більше не спрацює, і TTL не з'явиться ніколи. Клієнт, який дійде до ліміту, буде заблокований **назавжди**.

Тому три команди йдуть **однією транзакцією**: Redis виконує їх підряд, не перемежовуючи з командами інших клієнтів, — або всі, або жодна. У `redis-py` це `pipeline(transaction=True)`:

```python
with self.redis.pipeline(transaction=True) as pipe:        # MULTI … EXEC
    pipe.incr(key)
    pipe.expire(key, self.window, nx=True)
    pipe.ttl(key)
    count, _, ttl = pipe.execute()
```

А `EXPIRE … NX` замість умови `if count == 1` робить і повторний виклик безпечним: TTL ставиться, якщо його немає, — хоч на першому запиті, хоч на сотому. (`NX` для `EXPIRE` є в Redis 7+.)

### Як відповісти: `429` і заголовки { #theory-response }

| Що | Значення | Для кого |
|---|---|---|
| статус `429 Too Many Requests` | «забагато запитів» | будь-який HTTP-клієнт розуміє без документації |
| `Retry-After: 37` | через скільки секунд пробувати знову | застосунок Тараса може показати таймер і не повторювати зарано |
| `X-RateLimit-Limit: 5` | скільки всього можна у вікні | розробникові клієнта |
| `X-RateLimit-Remaining: 2` | скільки ще лишилось | клієнт може пригальмувати заздалегідь |

`Retry-After` — стандартний заголовок ([MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Retry-After)), `X-RateLimit-*` — поширена домовленість, не стандарт.

## Зміна в коді: `rate_limit.py` { #change }

Новий файл кроку [`mw_04_rate_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/mw_04_rate_limit):

```python
RATE_LIMIT = int(os.environ.get("RATE_LIMIT", "5"))       # скільки змін
RATE_WINDOW = int(os.environ.get("RATE_WINDOW", "60"))    # за скільки секунд


class RateLimiter:
    """Лічильник на ключ «дія + адреса клієнта», що живе window секунд."""

    def __init__(self, redis: Redis, limit: int = RATE_LIMIT, window: int = RATE_WINDOW) -> None:
        self.redis, self.limit, self.window = redis, limit, window

    def hit(self, client: str, action: str) -> tuple[bool, int, int]:
        """+1 до лічильника. Повертає (дозволено?, скільки запитів у вікні, секунд до нового вікна)."""
        key = f"rate:{action}:{client}"
        with self.redis.pipeline(transaction=True) as pipe:        # MULTI … EXEC
            pipe.incr(key)
            pipe.expire(key, self.window, nx=True)
            pipe.ttl(key)
            count, _, ttl = pipe.execute()
        log_step(f"Redis  INCR {key} → {count}   TTL {ttl} с   (ліміт {self.limit})")
        return count <= self.limit, count, ttl


def limit_writes(request: Request, response: Response, redis: RedisDep) -> None:
    """Залежність усіх ендпоінтів /notes. GET пропускає; зміни рахує; понад ліміт — 429."""
    if request.method == "GET":
        return
    limiter = RateLimiter(redis)
    client = request.client.host if request.client else "unknown"
    allowed, count, ttl = limiter.hit(client, "write")
    remaining = max(limiter.limit - count, 0)
    if not allowed:
        log_step(f"залежність limit_writes: ліміт для {client} вичерпано → 429")
        raise HTTPException(
            status_code=429,
            detail=f"Забагато змін: не більше {limiter.limit} за {limiter.window} с. Спробуй через {ttl} с.",
            headers={"Retry-After": str(ttl), "X-RateLimit-Limit": str(limiter.limit), "X-RateLimit-Remaining": "0"},
        )
    # response тут — «чернетка» заголовків: FastAPI перенесе їх у справжню відповідь ендпоінта
    response.headers["X-RateLimit-Limit"] = str(limiter.limit)
    response.headers["X-RateLimit-Remaining"] = str(remaining)
```

| Рядок | Навіщо |
|---|---|
| `redis: RedisDep` | той самий клієнт Redis з [розділу 13](13_cache.md) — залежність `scope="lifespan"` |
| `if request.method == "GET": return` | читання не обмежуємо: його вже береже кеш |
| `request.client.host` | адреса клієнта. За проксі (nginx) тут буде адреса проксі — про це [Rate limiting: хто такий клієнт](../06_middleware_cache_jobs/rate_limiting.md#client-key) |
| `raise HTTPException(429, headers=...)` | зупиняє обробку: ендпоінт і решта залежностей не викликаються |
| `response: Response` | параметр-«чернетка»: заголовки, дописані сюди, FastAPI перенесе в справжню відповідь ([офіційно](https://fastapi.tiangolo.com/uk/advanced/response-headers/#use-a-response-parameter)) |

## Зміна в коді: `main.py` — залежність на весь роутер { #change-main }

```python
# Залежність для всіх ендпоінтів роутера: сам роутер не змінюється
app.include_router(
    notes.router,
    dependencies=[Depends(limit_writes)],
    responses={429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)
```

`dependencies=[...]` у `include_router` — залежність виконується перед **кожним** ендпоінтом роутера, а її результат ендпоінтам не передається. `responses={429: ...}` — опис для `/docs`: у Swagger біля кожного ендпоінта `/notes` з'явиться відповідь `429`. `routers/notes.py` знову не змінився ([офіційно](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/#include-an-apirouter-with-a-custom-prefix-tags-responses-and-dependencies)).

### Чому залежність, а не middleware { #why-dependency }

Rate limit «для кожного запиту» звучить як робота для middleware з [розділу 12](12_middleware.md). Але:

| | Middleware | Залежність у `include_router` |
|---|---|---|
| де діє | на всі адреси, разом з `/docs`, `/health` — треба відфільтровувати | лише на `/notes` |
| доступ до Redis | ні до `RedisDep`; треба діставати клієнт інакше | `redis: RedisDep` — як усюди |
| синхронний `redis-py` | middleware — `async def`; синхронний виклик **заблокує** весь сервер, потрібен `redis.asyncio` | `def`-залежність FastAPI виконує в пулі потоків |
| видно в `/docs` | ні | так: `responses={429: ...}` |
| порядок з іншими | до пошуку маршруту — навіть для `404` | після пошуку маршруту, до інших залежностей |

Новинний агрегатор книги робить rate limit саме **middleware** — бо там увесь код асинхронний (`redis.asyncio`) і ліміт стоїть на `POST /api/scrape*`, дорогий збір новин. Порівняй: [Rate limit у новинному агрегаторі](../tutorials/04_middleware_redis/rate_limit.md#middleware). Обидва рішення правильні — кожне для свого коду.

## Результат { #result }

```bash
docker run -d --rm --name notes-redis -p 6379:6379 redis:7-alpine
REDIS_URL=redis://localhost:6379/0 RATE_LIMIT=3 fastapi dev
```

Ліміт тимчасово 3, щоб не друкувати зайвого. (Нижче Redis на порту 6392, сервер — на 8446.)

```text
$ for i in 1 2 3 4; do curl -s -o /dev/null -X POST http://127.0.0.1:8446/notes -H "Content-Type: application/json" -d "{\"title\": \"№$i\"}" -w "%{http_code}  Limit=%header{x-ratelimit-limit}  Remaining=%header{x-ratelimit-remaining}  Retry-After=%header{retry-after}\n"; done
201  Limit=3  Remaining=2  Retry-After=
201  Limit=3  Remaining=1  Retry-After=
201  Limit=3  Remaining=0  Retry-After=
429  Limit=3  Remaining=0  Retry-After=60
$ curl -i -X PATCH http://127.0.0.1:8446/notes/1 -H "Content-Type: application/json" -d '{"done": true}'
HTTP/1.1 429 Too Many Requests
retry-after: 60
x-ratelimit-limit: 3
x-ratelimit-remaining: 0
content-length: 104
content-type: application/json
x-process-time: 3.3ms
x-request-id: d35873c3
vary: Origin

{"detail":"Забагато змін: не більше 3 за 60 с. Спробуй через 60 с."}
$ curl -s -o /dev/null -w "%{http_code}\n" http://127.0.0.1:8446/notes
200
$ redis-cli GET rate:write:127.0.0.1
5
$ redis-cli TTL rate:write:127.0.0.1
60
```

`PATCH` теж зміна — і теж `429`. `GET` проходить. Лічильник — 5: заблоковані спроби теж рахуються. `X-Request-ID` і `X-Process-Time` є й у відповіді `429` — middleware обгортають і її.

Консоль сервера:

```text
──► POST /notes   тіло: {"title": "№1"}
  middleware add_request_id: ДО — номер запиту e9217e66
  middleware add_process_time: ДО — запускаємо секундомір
    Redis  INCR rate:write:127.0.0.1 → 1   TTL 60 с   (ліміт 3)
    залежність get_session: відкрили сесію
    ендпоінт create_note(note=NoteCreate(title='№1', done=False, content=''))
    SQL  INSERT INTO notes (title, done, content) VALUES (?, ?, ?)   параметри: ('№1', 0, '')
    SQL  COMMIT
    ...
    Redis  INCR notes:version → 1   (старі списки більше не читаються)
◄── 201 POST /notes · 32.1 мс

──► POST /notes   тіло: {"title": "№4"}
  middleware add_request_id: ДО — номер запиту 0d9bc973
  middleware add_process_time: ДО — запускаємо секундомір
    Redis  INCR rate:write:127.0.0.1 → 4   TTL 60 с   (ліміт 3)
    залежність limit_writes: ліміт для 127.0.0.1 вичерпано → 429
  middleware add_process_time: ПІСЛЯ — 1.2 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 429 POST /notes · 1.5 мс

──► PATCH /notes/1   тіло: {"done": true}
    ...
    Redis  INCR rate:write:127.0.0.1 → 5   TTL 60 с   (ліміт 3)
    залежність limit_writes: ліміт для 127.0.0.1 вичерпано → 429
◄── 429 PATCH /notes/1 · 3.8 мс
```

Зверни увагу на порядок: `Redis INCR` іде **до** `get_session`. Залежність роутера виконується першою — і на `429` сесія бази навіть не відкривається, `SQL` немає. Заблокований запит коштує серверу одну транзакцію в Redis і 1.5 мс.

Нове вікно — з `RATE_WINDOW=5`:

```text
$ RATE_LIMIT=3 RATE_WINDOW=5 fastapi dev --port 8447
POST 1 → 201  Retry-After=
POST 2 → 201  Retry-After=
POST 3 → 201  Retry-After=
POST 4 → 429  Retry-After=5
$ sleep 6
POST 5 → 201  Remaining=2
```

Ключ прожив 5 секунд і зник — лічба почалась з нуля.

??? question "Подумай: на `PATCH /notes/99` (нотатки немає) сервер відповість `404` чи `429`, якщо ліміт уже вичерпано? А якщо ні — чи зарахується ця спроба?"
    Якщо ліміт вичерпано — `429`: залежність роутера виконується раніше за `get_note_or_404`, тож до пошуку нотатки справа не дійде. Якщо ліміт ще є — спроба зарахується (`INCR` уже відбувся), а потім `get_note_or_404` відповість `404`. Ліміт рахує **спроби змін**, а не вдалі зміни.

### Слабке місце фіксованого вікна { #fixed-window-edge }

Фіксоване вікно рахує запити «з початку вікна», а не «за останні 60 секунд». Наприкінці старого вікна клієнт може використати залишок ліміту, а одразу після його кінця — увесь новий ліміт. Перевірка на `RateLimiter` цього кроку з лімітом 3 за 2 секунди: дочекались кінця вікна і слали запит кожні 50 мс протягом пів секунди:

```text
за 0.5 с пройшло 5 запитів при ліміті 3 за 2 с
```

На межі вікон — майже **подвійний** ліміт. Для нотаток це не страшно: мета — зупинити нескінченний цикл, а не порахувати кожен запит точно. Де треба точніше — є ковзний журнал, ковзний лічильник і token bucket: [Rate limiting: алгоритми](../06_middleware_cache_jobs/rate_limiting.md#algorithms), [фіксоване вікно на межі в новинному агрегаторі](../tutorials/04_middleware_redis/rate_limit.md#fixed-window).

## Правило { #rule }

- Ліміт рахують на сервері, у спільному для всіх процесів місці — Redis.
- `INCR` + `EXPIRE … NX` + `TTL` — однією транзакцією: ключ без TTL заблокує клієнта назавжди.
- Відповідь — `429` з `Retry-After`; бажано — `X-RateLimit-Limit` і `X-RateLimit-Remaining`.
- Ліміт для групи ендпоінтів — залежність у `include_router(dependencies=[...])`; роутер не змінюється, `429` видно в `/docs`.
- Фіксоване вікно просте, але на межі пропускає до 2× ліміту.

## Як це в Django { #django }

У самому Django rate limit **немає** — ні middleware, ні декоратора. Найчастіше беруть **throttling** з Django REST framework:

```python
# settings.py
REST_FRAMEWORK = {
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": "5/min", "notes_write": "5/min"},
}

# або для окремої view
class NoteViewSet(viewsets.ModelViewSet):
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "notes_write"
```

| Що | Django + DRF | FastAPI (цей крок) |
|---|---|---|
| де живе | `throttle_classes` у view / `DEFAULT_THROTTLE_CLASSES` | залежність `limit_writes` у `include_router` |
| рівень | view (як залежність), **не** `MIDDLEWARE` | роутер / ендпоінт |
| ліміт | рядок `"5/min"` у налаштуваннях | `RATE_LIMIT`, `RATE_WINDOW` зі змінних середовища |
| де лічильник | кеш Django (`CACHES`) — той самий Redis | Redis напряму |
| відповідь | `429` з `Retry-After` | `429` з `Retry-After`, `X-RateLimit-*` |
| хто клієнт | IP (`X-Forwarded-For` + `NUM_PROXIES`) або користувач | IP (`request.client.host`) |

Тобто і DRF вирішив, що rate limit — справа конкретних view, а не всього сайту. Офіційно: [DRF Throttling](https://www.django-rest-framework.org/api-guide/throttling/), [як задати політику](https://www.django-rest-framework.org/api-guide/throttling/#setting-the-throttling-policy), [ScopedRateThrottle](https://www.django-rest-framework.org/api-guide/throttling/#scopedratethrottle).

## Порівняння з попереднім кроком { #diff }

```bash
git diff --no-index --stat examples/notes_api/mw_03_redis_cache/notes_app examples/notes_api/mw_04_rate_limit/notes_app
```

```text
 .../notes_app/main.py                              | 37 ++++++------
 .../mw_04_rate_limit/notes_app/rate_limit.py       | 69 ++++++++++++++++++++++
 2 files changed, 89 insertions(+), 17 deletions(-)
```

| Файл | Зміна |
|---|---|
| `rate_limit.py` | **новий**: `RateLimiter`, залежність `limit_writes` |
| `main.py` | `include_router(..., dependencies=[Depends(limit_writes)], responses={429: ...})` |
| `routers/notes.py`, `storage.py`, `cache.py`, `middleware.py` | **без змін** |

## Що спробувати { #try }

1. Відкрий `/docs`: біля `POST /notes` з'явилась відповідь `429`.
2. Прибери `nx=True` у `expire`, задай `RATE_WINDOW=5` і надсилай `POST` кожні 2 секунди. Чи настане колись нове вікно?
3. Заміни транзакцію на «`incr`, а потім `if count == 1: expire`», і в Redis створи ключ без TTL: `redis-cli SET rate:write:127.0.0.1 99`. Що відповідає сервер і коли це закінчиться?
4. Додай обмеження і для `GET`, але м'якше — 60 за хвилину (окремий ключ `rate:read:...`).
5. Запусти `pytest -q` — тест `test_window_key_always_has_ttl` перевіряє, що ключ завжди має TTL.

## Перевір себе { #questions }

??? question "Що означає `NX` у `EXPIRE key 60 NX` і що буде без нього?"
    «Задати TTL, лише якщо його ще немає». Без `NX` кожен запит продовжував би вікно на 60 секунд, і клієнт, що стукає безперервно, ніколи б не отримав нового вікна.

??? question "Чому `INCR` і `EXPIRE` — в одній транзакції?"
    Щоб між ними не з'явився ключ без TTL: падіння процесу чи обрив з'єднання між двома окремими командами лишив би вічний лічильник і вічне блокування.

??? question "Чому на `429` у консолі немає рядка «залежність get_session: відкрили сесію»?"
    Залежність `limit_writes` підключена на рівні роутера і виконується першою. Вона кидає `HTTPException(429)`, і решта залежностей — сесія, пошук нотатки — уже не викликаються.

??? question "Чому rate limit тут — залежність, а в новинному агрегаторі — middleware?"
    Тут ліміт потрібен лише ендпоінтам `/notes`, клієнт Redis синхронний (у `def`-залежності він не блокує сервер), а `429` видно в `/docs`. У новинному агрегаторі весь код асинхронний (`redis.asyncio`), і middleware з фільтром на `POST /api/scrape*` — природне місце.

??? question "Ліміт 5 за 60 с. Скільки змін клієнт може зробити за 2 секунди, якщо вони припадуть на межу двох вікон?"
    До 10: 5 наприкінці старого вікна і 5 на початку нового. Це слабке місце фіксованого вікна; ковзні алгоритми рахують «за останні 60 секунд» і такого не пропускають.

## Що далі { #next }

**Точка росту.** Нотатки тепер мають усе, що потрібно маленькому справжньому API: базу з міграціями, журнал і номери запитів, кеш і захист від надто старанних клієнтів. Лишилась одна велика дірка: API не знає, **хто** робить запит. Будь-хто може прочитати, змінити й видалити будь-яку нотатку. Тарас хоче, щоб його нотатки бачив лише він, — це [розділ 15](15_auth.md): паролі, вхід і токени.

Документація: [`INCR`](https://redis.io/docs/latest/commands/incr/) (там же — патерн rate limiter), [`EXPIRE`](https://redis.io/docs/latest/commands/expire/), [транзакції Redis](https://redis.io/docs/latest/develop/interact/transactions/), [`429` у MDN](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/429), [залежності роутера](https://fastapi.tiangolo.com/uk/tutorial/bigger-applications/#include-an-apirouter-with-a-custom-prefix-tags-responses-and-dependencies).
