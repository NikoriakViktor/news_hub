---
title: "Права доступу у FastAPI: кожен бачить лише свої дані"
description: "Як у FastAPI показати користувачу лише його записи: owner_id з токена, 404 замість 403 для чужого, кеш на кожного користувача й захист входу від перебору."
---

# Права доступу у FastAPI: кожен бачить лише свої дані { #owner }

**Коротко.** Щоб кожен бачив лише своє, зберігай у записі `owner_id` і додавай його до кожного запиту в базу. Власника бери з токена, а не з тіла запиту. Чужий запис повертай як `404`, щоб не видати, що він існує, а в ключ кешу додай користувача.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 16 з 24 · [← 15. JWT: вхід і паролі](15_auth.md) · [17. Тести: pytest і CI →](17_testing.md)
> Код: [`auth_03_owner`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_03_owner) — власник нотатки, [`auth_04_login_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_04_login_limit) — ліміт спроб входу; головне: [`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/notes_app/storage.py), [`cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/notes_app/cache.py), [`0004_add_note_owner.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/migrations/versions/0004_add_note_owner.py), [`rate_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_04_login_limit/notes_app/rate_limit.py).
> Теорія: [Авторизація](../08_security/authorization.md), [BOLA: чужий об'єкт](../08_security/authorization.md#bola), [OWASP API Top 10](../08_security/owasp_api_top10.md#api1-api3-api5), [ліміт входу](../08_security/secrets_and_headers.md#login-rate-limit).

> **Що ти винесеш з цього розділу.** Кожна нотатка отримає власника, і кожен користувач бачитиме й змінюватиме **лише свої**. Ти зрозумієш, чому чужа нотатка — це `404`, а не `403`, і чому власника беруть з токена, а не з тіла запиту. Ти побачиш наживо, як кеш з розділу 13 віддає Тарасу нотатки Олени, — і виправиш це одним словом у ключі. Наостанок закриєш перебір паролів: шоста спроба входу за хвилину — `429`. А роутер нотаток так і не зміниться.

## Де ми зараз { #where }

Після [розділу 15](15_auth.md) сервер знає, хто робить запит: `CurrentUser` з токена, без токена — `401`. Але нотатки спільні: Тарас з токеном бачить і може видалити нотатки Олени.

## Історія: «а це чиє?» { #story }

Олена — мама Дмитра і перша справжня користувачка його застосунку: він завів їй акаунт номер 1, тож усі нотатки, що вже були в базі, тепер записані на неї. Олена й Тарас тепер обоє мають акаунти. Тарас відкриває застосунок і бачить «Купити молоко», «Вивчити FastAPI», «Подзвонити мамі» — це нотатки Олени. Він тисне «Видалити» на чужій нотатці — і сервер слухняно видаляє: токен же справжній.

— Сервер знає, що це я, — каже Тарас. — Чому він не знає, що нотатка не моя?

Бо в таблиці `notes` немає жодного слова про власника. Автентифікація каже «хто ти», а питання «чи твоє це» — **авторизація** — потребує даних: у кожної нотатки має бути `owner_id`.

??? question "Подумай: де перевіряти «нотатка моя?» — у кожному з п'яти ендпоінтів, у `get_note_or_404` чи ще глибше?"
    Найглибше, де можна, — у **сховищі**. Якщо перевірка в кожному ендпоінті, рано чи пізно новий ендпоінт її забуде (класична дірка: сайт перевіряв, а API — ні). Якщо сховище в принципі не бачить чужих рядків — кожен ендпоінт, теперішній і майбутній, отримує правило безкоштовно.

## Ідея: особиста шафка в роздягальні { #idea }

У спортзалі на ключі від шафки — номер. Ти бачиш і відкриваєш лише свою шафку. Чужі шафки для тебе **не існують**: ти не знаєш, що в них, і навіть не знаєш, чи вони зайняті. Адміністратор на рецепції не перевіряє, чи «можна» тобі в шафку 17, — твій ключ просто до неї не підходить.

- **Ключ з номером** — токен з іменем (`CurrentUser`).
- **Твоя шафка** — `WHERE owner_id = <твій id>` у кожному запиті до бази.
- **Чужа шафка «не існує»** — `404 Нотатку не знайдено`, а не `403 Не можна`.

## Теорія: авторизація на рівні об'єкта { #theory }

### Власник у таблиці: міграція `0004` { #migration }

```python title="auth_03_owner/migrations/versions/0004_add_note_owner.py (фрагмент)"
def upgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.Integer(), server_default='1', nullable=False))
        batch_op.create_foreign_key('fk_notes_owner_id_users', 'users', ['owner_id'], ['id'])
    notes = sa.table('notes', sa.column('title', sa.String), sa.column('done', sa.Boolean),
                     sa.column('content', sa.Text), sa.column('owner_id', sa.Integer))
    op.bulk_insert(notes, [{"title": "Купити корм коту", "done": False, "content": "", "owner_id": 2}])
```

Нотатки, які вже є, отримують власника `1` (Олена) через `server_default` — та сама ідея, що з полем `content` у [розділі 11](11_migrations.md). `ForeignKey` не дасть записати `owner_id`, якого немає в `users`. І одна нотатка Тараса — щоб було що порівнювати. Запуск:

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, create notes table
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, create users table
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, add note owner
$ python -c "import sqlite3; print(sqlite3.connect('notes.db').execute('SELECT id, title, owner_id FROM notes').fetchall())"
[(1, 'Купити молоко', 1), (2, 'Вивчити FastAPI', 1), (3, 'Подзвонити мамі', 1), (4, 'Купити корм коту', 2)]
```

### Сховище одного користувача { #owner-storage }

`NoteStorage` тепер створюється **для конкретного власника** і кожен свій SQL доповнює `owner_id = …`:

```python title="auth_03_owner/notes_app/storage.py (фрагмент)"
class NoteStorage:
    """Нотатки ОДНОГО користувача (owner_id). Чужих нотаток це сховище не бачить узагалі."""

    def __init__(self, session: Session, owner_id: int) -> None:
        self.session = session
        self.owner_id = owner_id

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        query = select(NoteRow).where(NoteRow.owner_id == self.owner_id, NoteRow.title.contains(search))
        ...

    def create(self, data: NoteCreate) -> Note:
        row = NoteRow(**data.model_dump(), owner_id=self.owner_id)      # власник — з токена, не з тіла
        ...

    def _own_row(self, note_id: int) -> NoteRow | None:
        """Рядок за id, лише якщо він належить owner_id. session.get шукає лише за id — тому окремий select."""
        return self.session.scalar(select(NoteRow).where(NoteRow.id == note_id, NoteRow.owner_id == self.owner_id))
```

`get`, `update` і `delete` ідуть через `_own_row`. Звідки береться `owner_id`? З залежності — ланцюжок з [розділу 6](06_dependencies.md) отримав ще одну ланку:

```python title="auth_03_owner/notes_app/dependencies.py (фрагмент)"
def get_cached_storage(session: SessionDep, redis: RedisDep, user: CurrentUser) -> NoteStorage:
    """Сховище на один запит: сесія цього запиту + кеш у Redis + власник з токена."""
    return CachedNoteStorage(session, NoteCache(redis, user.id), owner_id=user.id)


# Ім'я StorageDep те саме, тому routers/notes.py не змінився жодним символом
StorageDep = Annotated[NoteStorage, Depends(get_cached_storage)]
```

```mermaid
flowchart LR
    tok["Authorization:<br>Bearer токен Тараса"] --> cu["get_current_user<br>User(id=2)"]
    cu --> st["get_cached_storage<br>NoteStorage(owner_id=2)"]
    st --> nd{"get_note_or_404(1):<br>WHERE id=1 AND owner_id=2"}
    nd -->|рядок є| ok["ендпоінт → 200"]
    nd -->|рядка немає| nf["404 Нотатку 1 не знайдено"]
    class tok,cu,st step;
    class nd decision;
    class ok success;
    class nf error;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Роутер `routers/notes.py` — **без змін**, уже вчетверте поспіль (база, кеш, ліміт, а тепер і власник): ендпоінти працюють з `StorageDep` і `NoteDep`, а що за ними стоїть — не їхня справа.

### Чому `404`, а не `403` { #why-404 }

`403 Forbidden` означає «нотатка 1 існує, але тобі не можна». Це вже відповідь: тепер Тарас знає, що id `1` зайнятий, може перебрати id і порахувати чужі нотатки, дізнатися, коли їх створюють. `404` для чужої і для неіснуючої нотатки однаковий — з відповіді нічого не дізнаєшся.

Ця дірка — №1 у [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/): **BOLA** (Broken Object Level Authorization), вона ж IDOR — «підстав чужий id в адресу». У загальному [OWASP Top 10](https://owasp.org/Top10/A01_2021-Broken_Access_Control/) — A01 «зламаний контроль доступу».

??? question "Подумай: а коли `403` правильний?"
    Коли користувач **законно бачить** об'єкт, але не може його **змінити**. Наприклад, у спільній групі: Тарас бачить нотатку Олени, але редагувати її може лише автор — тоді `PATCH` → `403`, бо приховувати існування нотатки вже нема сенсу. У наших нотатках груп немає, тому все чуже — `404`.

## Результат: Олена і Тарас { #result }

```text
$ curl -s -H "Authorization: Bearer $TARAS" localhost:8000/notes
[{"id":4,"title":"Купити корм коту","done":false,"content":""}]

$ curl -s -H "Authorization: Bearer $OLENA" localhost:8000/notes
[{"id":1,"title":"Купити молоко","done":false,"content":""},{"id":2,"title":"Вивчити FastAPI","done":false,"content":""},{"id":3,"title":"Подзвонити мамі","done":true,"content":""}]
```

Тарас пробує чужу нотатку `1` — читати, змінити, видалити — і неіснуючу `999`:

```text
{"detail":"Нотатку 1 не знайдено"} 404        GET    /notes/1
{"detail":"Нотатку 1 не знайдено"} 404        PATCH  /notes/1
{"detail":"Нотатку 1 не знайдено"} 404        DELETE /notes/1
{"detail":"Нотатку 999 не знайдено"} 404      GET    /notes/999
```

Консоль `GET /notes/1` від Тараса — видно, що SQL просто не знаходить рядка:

```text
──► GET /notes/1
  middleware add_request_id: ДО — номер запиту 4f4d1528
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    SQL  SELECT users.id, users.username, users.password_hash FROM users WHERE users.username = ?   параметри: ('taras',)
    залежність get_current_user(username='taras')
    залежність get_note_or_404(note_id=1)
    SQL  SELECT notes.id, notes.title, notes.done, notes.content, notes.owner_id FROM notes WHERE notes.id = ? AND notes.owner_id = ?   параметри: (1, 2)
    залежність get_session: закриваємо сесію
  middleware add_process_time: ПІСЛЯ — 5.8 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 404 GET /notes/1 · 6.1 мс
```

### Власник — з токена, не з тіла { #owner-from-token }

А якщо Тарас схитрує і сам надішле `owner_id`?

```text
$ curl -s -X POST -H "Authorization: Bearer $TARAS" -H 'Content-Type: application/json' \
       -d '{"title":"Моя нотатка","owner_id":1}' localhost:8000/notes
{"id":5,"title":"Моя нотатка","done":false,"content":""} 201
$ python -c "import sqlite3; print(sqlite3.connect('notes.db').execute('SELECT id, title, owner_id FROM notes').fetchall())"
[..., (4, 'Купити корм коту', 2), (5, 'Моя нотатка', 2)]
```

Нотатка — Тарасова (`owner_id = 2`). У `NoteCreate` поля `owner_id` немає, а Pydantic за замовчуванням **ігнорує** невідомі поля. Сховище ставить власника з токена. Правило: усе, що стосується прав, сервер бере з **перевіреного** джерела (токена), а не з того, що клієнт написав у тілі. Протилежна помилка — модель входу, яка приймає «зайві» поля на кшталт `owner_id` чи `is_admin`, — має назву mass assignment ([BOPLA](../08_security/authorization.md#bopla)).

## Пастка: кеш, який не знає про власника { #cache-leak }

У [розділі 13](13_cache.md) ключ кешу складався з версії і параметрів запиту: `notes:list:v0:done=None&limit=10&search=&skip=0`. Тоді нотатки були спільні — і ключ був правильний. Тепер той самий `GET /notes?limit=10` від Олени і від Тараса — **різні** відповіді. А ключ?

Ось копія кроку `auth_03_owner`, де ключ і версія **без** `owner_id` (як було в розділі 13). Запуск: спершу Олена, потім Тарас:

```text
== olena
[{"id":1,"title":"Купити молоко",...},{"id":2,"title":"Вивчити FastAPI",...},{"id":3,"title":"Подзвонити мамі",...}]
== taras (ключ без власника)
[{"id":1,"title":"Купити молоко",...},{"id":2,"title":"Вивчити FastAPI",...},{"id":3,"title":"Подзвонити мамі",...}]
```

```text
──► GET /notes
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
    Redis  SET notes:list:v0:done=None&limit=10&search=&skip=0 EX 60
──► GET /notes
    Redis  GET notes:list:v0:done=None&limit=10&search=&skip=0 → є (HIT)
```

Тарас отримав нотатки Олени — **без жодного SQL**. Фільтр `WHERE owner_id = 2` у сховищі навіть не виконувався: кеш відповів раніше. Уся авторизація з попереднього розділу обійдена однією старою оптимізацією.

Виправлення — власник у ключі й своя версія:

```python title="auth_03_owner/notes_app/cache.py (фрагмент)"
class NoteCache:
    def __init__(self, redis: Redis, owner_id: int) -> None:
        self.redis = redis
        self.owner_id = owner_id
        self.VERSION_KEY = f"notes:{owner_id}:version"

    def key(self, **params: object) -> str:
        version = int(self.redis.get(self.VERSION_KEY) or 0)
        return f"notes:{self.owner_id}:list:v{version}:" + urlencode(sorted(params.items()))
```

Той самий сценарій на справжньому кроці `auth_03_owner`:

```text
== taras
[{"id":4,"title":"Купити корм коту","done":false,"content":""}]

    Redis  GET notes:1:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
    Redis  SET notes:1:list:v0:done=None&limit=10&search=&skip=0 EX 60
    Redis  GET notes:2:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
```

Своя версія теж важлива: зміна в нотатках Олени (`INCR notes:1:version`) не скидає кеш Тараса. Тест `test_cache_does_not_mix_users` у кроці перевіряє саме цей сценарій — і падає, якщо прибрати `owner_id` з ключа.

??? question "Подумай: які ще дані в кеші залежать від користувача? Як не пропустити такий ключ?"
    Усе, що віддається після авторизації: списки, лічильники, профіль. Просте правило: якщо відповідь залежить від `CurrentUser`, ідентифікатор користувача — **частина ключа**. Надійніше, коли кеш живе поруч з фільтром (як тут — у `NoteCache`, який створюється з `owner_id`): забути власника тоді важче, ніж у загальному кеші відповідей.

## Частина 2. Перебір паролів: ліміт на `/token` { #login-limit }

Після розділу 15 `POST /token` можна викликати скільки завгодно разів. Хеш Argon2 сповільнює перебір до ~20 спроб на секунду на одне ядро — але цього досі вистачить, щоб за ніч перебрати словник популярних паролів. OWASP називає це [A07 — збої автентифікації](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/).

Рішення ти вже маєш з [розділу 14](14_rate_limit.md): той самий `RateLimiter`, інший ключ і свій ліміт:

```python title="auth_04_login_limit/notes_app/rate_limit.py (фрагмент)"
LOGIN_LIMIT = int(os.environ.get("LOGIN_LIMIT", "5"))
LOGIN_WINDOW = int(os.environ.get("LOGIN_WINDOW", "60"))


def limit_login(request: Request, redis: RedisDep) -> None:
    """Залежність POST /token: понад LOGIN_LIMIT спроб за LOGIN_WINDOW с з однієї адреси → 429."""
    limiter = RateLimiter(redis, limit=LOGIN_LIMIT, window=LOGIN_WINDOW)
    client = request.client.host if request.client else "unknown"
    allowed, _, ttl = limiter.hit(client, "login")
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Забагато спроб входу: ...", headers={"Retry-After": str(ttl)})
```

```python title="auth_04_login_limit/notes_app/main.py (фрагмент)"
app.include_router(
    auth.router,
    dependencies=[Depends(limit_login)],                    # кожна спроба входу рахується
    responses={429: {"description": "Забагато спроб входу: зачекай Retry-After секунд"}},
)
```

`routers/auth.py` не змінився — так само, як роутер нотаток у розділі 14. Запуск: п'ять неправильних паролів, а шостим — правильний:

```text
401 401 401 401 401 429
retry-after: 60
{"detail":"Забагато спроб входу: не більше 5 за 60 с. Спробуй через 60 с."}

    Redis  INCR rate:login:127.0.0.1 → 1   TTL 60 с   (ліміт 5)
    ...
    Redis  INCR rate:login:127.0.0.1 → 5   TTL 60 с   (ліміт 5)
    Redis  INCR rate:login:127.0.0.1 → 6   TTL 60 с   (ліміт 5)
    залежність limit_login: спроби входу для 127.0.0.1 вичерпано → 429
```

Навіть правильний пароль у межах вікна — `429`: ліміт рахує **кожну** спробу, бо сервер не може знати наперед, чи вона вдала, не виконавши дорогої перевірки хешу. Ключ `rate:login:…` окремий від `rate:write:…`: ліміт змін нотаток не заважає входу, і навпаки.

??? question "Подумай: ліміт — за адресою. Що, якщо зловмисник має тисячу адрес? А якщо Олена й Тарас сидять за одним офісним NAT?"
    Тисяча адрес обійде ліміт «на адресу» — тому його доповнюють лімітом **на ім'я користувача** за невдалими спробами (так зроблено в новинному агрегаторі книги, див. [розділ 24](next.md)). Офіс за одним NAT — зворотний бік: колеги ділять один ліміт. За проксі треба брати справжню адресу клієнта з `X-Forwarded-For`, але лише від довіреного проксі ([проксі](../08_security/secrets_and_headers.md#proxy)).

## Правило { #rule }

> Права на дані — у **сховищі**, а не в кожному ендпоінті: запит до бази завжди з `WHERE owner_id = <з токена>`. Чуже — `404`, як неіснуюче. Власник — з токена, ніколи з тіла. Кеш, що віддає дані після авторизації, має користувача в ключі. А вхід, як і будь-яку дорогу дію, обмежують за частотою.

## Як це в Django { #django }

| Що | FastAPI (цей розділ) | Django + DRF |
|---|---|---|
| власник у моделі | `owner_id` + `ForeignKey`, міграція `0004` | `owner = models.ForeignKey(User, on_delete=models.CASCADE)` + `makemigrations` |
| «лише свої» | `NoteStorage(session, owner_id)` | `get_queryset(): return Note.objects.filter(owner=self.request.user)` |
| чужа нотатка | `404` зі сховища | `404` від `get_object_or_404` над відфільтрованим queryset |
| власник при створенні | сховище: `owner_id=self.owner_id` | `perform_create(serializer): serializer.save(owner=self.request.user)` |
| «лише для тих, хто увійшов» | `CurrentUser` у залежностях роутера | `permission_classes = [IsAuthenticated]` |
| «читати можна, змінювати — лише автор» | (немає груп) | власний клас `IsOwnerOrReadOnly` з `has_object_permission` |
| ліміт входу | `limit_login`, `rate:login:<адреса>` у Redis | `ScopedRateThrottle`, `throttle_scope = "login"`, `DEFAULT_THROTTLE_RATES = {"login": "5/min"}` |
| кеш на користувача | `owner_id` у ключі вручну | `cache_page` + `vary_on_cookie` / `vary_on_headers("Authorization")` |

Документація DRF: [дозволи](https://www.django-rest-framework.org/api-guide/permissions/), [`ScopedRateThrottle`](https://www.django-rest-framework.org/api-guide/throttling/#scopedratethrottle). Django-книга: [дозволи](https://nikoriak.dev/notes_chat_app/07_auth_and_security/permissions_full/).

## Порівняння з попереднім кроком { #diff }

```text
$ git diff --no-index --stat auth_02_token auth_03_owner          (без README)
.../migrations/versions/0004_add_note_owner.py     | 34 +++++++++++++
.../notes_app/cache.py                             | 20 +++++---
.../notes_app/dependencies.py                      | 59 +++++++++++-----------
{auth_02_token => auth_03_owner}/notes_app/main.py | 23 ++++-----
.../notes_app/storage.py                           | 30 ++++++-----
.../notes_app/tables.py                            |  6 ++-
.../tests/test_main.py                             | 41 +++++++++++++++
8 files changed, 151 insertions(+), 66 deletions(-)

$ git diff --no-index --stat auth_03_owner auth_04_login_limit    (без README)
.../notes_app/main.py                              | 28 ++++++++++++----------
.../notes_app/rate_limit.py                        | 21 ++++++++++++++++
.../tests/test_main.py                             | 21 ++++++++++++++++
4 files changed, 58 insertions(+), 14 deletions(-)
```

Ні `routers/notes.py`, ні `routers/auth.py` у списках немає.

## Що спробувати { #try }

1. Увійди як `olena` і `taras` у двох вкладках `/docs` (Authorize) і переконайся, що кожен бачить лише своє.
2. Як Тарас спробуй `PATCH /notes/1` — і подивись у консоль: який SQL пішов у базу?
3. Зареєструй `marta`: скільки нотаток вона бачить? Чому?
4. Запусти сервер з `LOGIN_LIMIT=2 LOGIN_WINDOW=10` і перевір, що через 10 секунд вхід знову працює.
5. Прибери `owner_id` з ключа в `cache.py` і запусти `pytest -q`: який тест упаде і що він каже?

## Перевір себе { #questions }

??? question "Чому перевірку «нотатка моя» зроблено в сховищі, а не в ендпоінтах?"
    Одне місце для правила: усі теперішні й майбутні ендпоінти отримують його через `StorageDep`, і жоден не може «забути» перевірку. Роутер навіть не змінився.

??? question "Тарас робить `GET /notes/1` на нотатку Олени. Чому `404`, а не `403`?"
    `403` підтвердив би, що нотатка 1 існує. `404` однаковий для чужого і неіснуючого — з відповіді нічого не дізнатися. Це захист від BOLA/IDOR.

??? question "Тарас надіслав `{"title": "…", "owner_id": 1}`. Чия нотатка вийде і чому?"
    Тараса. `NoteCreate` не має поля `owner_id`, Pydantic його ігнорує, а сховище ставить `owner_id` з токена.

??? question "Чому після розділу 16 кеш списку з розділу 13 став небезпечним і як це виправлено?"
    Ключ не залежав від користувача: однакові параметри — однаковий ключ, і Тарас отримував з кешу список Олени без жодного SQL. Тепер `owner_id` — частина ключа і версії.

??? question "Чому ліміт входу рахує і вдалі спроби?"
    Щоб не залежати від результату дорогої перевірки і не підказувати, яка спроба вдала. П'ять спроб на хвилину вистачає людині; скрипту для перебору — ні.

## Що далі { #next }

**Точка росту.** Нотатки тепер — справжній маленький сервіс з користувачами. Але чи справді все це працює — і чи працюватиме після наступної зміни? Розкладемо тести на шари, підмінимо залежності, виміряємо покриття й віддамо все конвеєру — [розділ 17](17_testing.md).

Документація: [OWASP API1:2023 BOLA](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/), [OWASP A01](https://owasp.org/Top10/A01_2021-Broken_Access_Control/), [OWASP A07](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/), [FastAPI: поточний користувач](https://fastapi.tiangolo.com/uk/tutorial/security/get-current-user/), [DRF: дозволи](https://www.django-rest-framework.org/api-guide/permissions/).
