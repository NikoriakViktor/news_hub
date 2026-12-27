---
title: "FastAPI User Permissions: Users See Only Their Own Data"
description: "FastAPI user permissions in practice: owner_id from the token, 404 instead of 403 for someone else's item, a cache per user and a limit on login attempts."
---

# FastAPI User Permissions: Users See Only Their Own Data { #owner }

**In short.** To let everyone see only their own data, store `owner_id` in the item and add it to every database query. Take the owner from the token, not from the request body. Return someone else's item as `404` so as not to reveal that it exists, and put the user into the cache key.

> Route ["Zero to Hero: Notes"](index.md) · chapter 16 of 24 · [← 15. JWT: Login and Passwords](15_auth.md) · [17. Tests: pytest and CI →](17_testing.md)
> Code: [`auth_03_owner`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_03_owner) — the note's owner, [`auth_04_login_limit`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_04_login_limit) — a limit on login attempts; the main files: [`storage.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/notes_app/storage.py), [`cache.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/notes_app/cache.py), [`0004_add_note_owner.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_03_owner/migrations/versions/0004_add_note_owner.py), [`rate_limit.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_04_login_limit/notes_app/rate_limit.py).
> Theory: [Authorization](../08_security/authorization.md), [BOLA: someone else's object](../08_security/authorization.md#bola), [OWASP API Top 10](../08_security/owasp_api_top10.md#api1-api3-api5), [login limit](../08_security/secrets_and_headers.md#login-rate-limit).

> **What you will take away from this chapter.** Every note will get an owner, and every user will see and change **only their own**. You will understand why someone else's note is a `404` and not a `403`, and why the owner is taken from the token and not from the request body. You will watch the cache from chapter 13 hand Olena's notes to Taras, live, and fix it with one word in the key. Finally you will stop password guessing: the sixth login attempt within a minute gets `429`. And the notes router will not change at all.

## Where we are { #where }

After [chapter 15](15_auth.md) the server knows who is making a request: `CurrentUser` from the token, and `401` without a token. But the notes are shared: Taras with a token sees Olena's notes and can delete them.

## Story: "and whose is this?" { #story }

Olena is Dmytro's mum and the first real user of his app: he made her account number 1, so all the notes that were already in the database are now written down as hers. Olena and Taras both have accounts now. Taras opens the app and sees "Купити молоко" ("Buy milk"), "Вивчити FastAPI" ("Learn FastAPI"), "Подзвонити мамі" ("Call mum"): these are Olena's notes. He taps "Delete" on a note that is not his, and the server obediently deletes it: the token is real, after all.

"The server knows it is me," says Taras. "Why does it not know the note is not mine?"

Because there is not a word about an owner in the `notes` table. Authentication says "who you are", but the question "is it yours?" — **authorization** — needs data: every note has to have an `owner_id`.

??? question "Think: where should you check “is this note mine?” — in each of the five endpoints, in `get_note_or_404`, or even deeper?"
    As deep as you can: in the **storage**. If the check is in every endpoint, sooner or later a new endpoint will forget it (a classic hole: the site checked, and the API did not). If the storage cannot see other people's rows at all, every endpoint, present and future, gets the rule for free.

## Idea: your own locker in the changing room { #idea }

At the gym your locker key has a number on it. You see and open only your own locker. Other lockers **do not exist** for you: you do not know what is in them, and you do not even know whether they are taken. The person at the front desk does not check whether you are "allowed" into locker 17: your key simply does not fit it.

- **The key with a number** is the token with a name (`CurrentUser`).
- **Your locker** is `WHERE owner_id = <your id>` in every query to the database.
- **Someone else's locker "does not exist"**: `404 Нотатку не знайдено` ("Note not found"), not `403 Forbidden`.

## Theory: authorization at the object level { #theory }

### The owner in the table: migration `0004` { #migration }

```python title="auth_03_owner/migrations/versions/0004_add_note_owner.py (fragment)"
def upgrade() -> None:
    with op.batch_alter_table('notes', schema=None) as batch_op:
        batch_op.add_column(sa.Column('owner_id', sa.Integer(), server_default='1', nullable=False))
        batch_op.create_foreign_key('fk_notes_owner_id_users', 'users', ['owner_id'], ['id'])
    notes = sa.table('notes', sa.column('title', sa.String), sa.column('done', sa.Boolean),
                     sa.column('content', sa.Text), sa.column('owner_id', sa.Integer))
    op.bulk_insert(notes, [{"title": "Купити корм коту", "done": False, "content": "", "owner_id": 2}])
```

The notes that already exist get owner `1` (Olena) through `server_default`, the same idea as with the `content` field in [chapter 11](11_migrations.md). `ForeignKey` will not let you write an `owner_id` that is not in `users`. There is also one note of Taras, so that there is something to compare. Running it:

```text
$ alembic upgrade head
INFO  [alembic.runtime.migration] Running upgrade  -> 0001, create notes table
INFO  [alembic.runtime.migration] Running upgrade 0001 -> 0002, add note content
INFO  [alembic.runtime.migration] Running upgrade 0002 -> 0003, create users table
INFO  [alembic.runtime.migration] Running upgrade 0003 -> 0004, add note owner
$ python -c "import sqlite3; print(sqlite3.connect('notes.db').execute('SELECT id, title, owner_id FROM notes').fetchall())"
[(1, 'Купити молоко', 1), (2, 'Вивчити FastAPI', 1), (3, 'Подзвонити мамі', 1), (4, 'Купити корм коту', 2)]
```

### A storage of one user { #owner-storage }

`NoteStorage` is now created **for a particular owner** and adds `owner_id = …` to every one of its SQL commands:

```python title="auth_03_owner/notes_app/storage.py (fragment)"
class NoteStorage:
    """The notes of ONE user (owner_id). This storage does not see other people's notes at all."""

    def __init__(self, session: Session, owner_id: int) -> None:
        self.session = session
        self.owner_id = owner_id

    def list(self, search: str = "", done: bool | None = None, skip: int = 0, limit: int = 10) -> list[Note]:
        query = select(NoteRow).where(NoteRow.owner_id == self.owner_id, NoteRow.title.contains(search))
        ...

    def create(self, data: NoteCreate) -> Note:
        row = NoteRow(**data.model_dump(), owner_id=self.owner_id)      # the owner comes from the token, not from the body
        ...

    def _own_row(self, note_id: int) -> NoteRow | None:
        """The row by id, only if it belongs to owner_id. session.get searches by id only, hence a separate select."""
        return self.session.scalar(select(NoteRow).where(NoteRow.id == note_id, NoteRow.owner_id == self.owner_id))
```

`get`, `update` and `delete` go through `_own_row`. Where does `owner_id` come from? From a dependency: the chain from [chapter 6](06_dependencies.md) got one more link:

```python title="auth_03_owner/notes_app/dependencies.py (fragment)"
def get_cached_storage(session: SessionDep, redis: RedisDep, user: CurrentUser) -> NoteStorage:
    """Storage for one request: this request's session + the cache in Redis + the owner from the token."""
    return CachedNoteStorage(session, NoteCache(redis, user.id), owner_id=user.id)


# The name StorageDep is the same, so routers/notes.py has not changed by a single character
StorageDep = Annotated[NoteStorage, Depends(get_cached_storage)]
```

```mermaid
flowchart LR
    tok["Authorization:<br>Bearer Taras's token"] --> cu["get_current_user<br>User(id=2)"]
    cu --> st["get_cached_storage<br>NoteStorage(owner_id=2)"]
    st --> nd{"get_note_or_404(1):<br>WHERE id=1 AND owner_id=2"}
    nd -->|row found| ok["endpoint → 200"]
    nd -->|no row| nf["404 Note 1 not found"]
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

The router `routers/notes.py` is **unchanged**, for the fourth time in a row (database, cache, limit, and now the owner): the endpoints work with `StorageDep` and `NoteDep`, and what is behind them is not their business.

### Why `404` and not `403` { #why-404 }

`403 Forbidden` means "note 1 exists, but you are not allowed". That is already an answer: now Taras knows that id `1` is taken, he can try ids one by one and count other people's notes, and find out when they are created. `404` is the same for someone else's note and for one that does not exist: the response tells you nothing.

This hole is number 1 in the [OWASP API Security Top 10](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/): **BOLA** (Broken Object Level Authorization), also known as IDOR: "put someone else's id into the address". In the general [OWASP Top 10](https://owasp.org/Top10/A01_2021-Broken_Access_Control/) it is A01, "broken access control".

??? question "Think: and when is `403` right?"
    When the user **rightfully sees** the object but may not **change** it. For example, in a shared group: Taras sees Olena's note, but only the author may edit it. Then `PATCH` → `403`, because there is no point any more in hiding that the note exists. Our notes have no groups, so everything that is not yours is `404`.

## Result: Olena and Taras { #result }

```text
$ curl -s -H "Authorization: Bearer $TARAS" localhost:8000/notes
[{"id":4,"title":"Купити корм коту","done":false,"content":""}]

$ curl -s -H "Authorization: Bearer $OLENA" localhost:8000/notes
[{"id":1,"title":"Купити молоко","done":false,"content":""},{"id":2,"title":"Вивчити FastAPI","done":false,"content":""},{"id":3,"title":"Подзвонити мамі","done":true,"content":""}]
```

Taras tries someone else's note `1` (read, change, delete) and a note that does not exist, `999` (`Нотатку 1 не знайдено` means "Note 1 not found"):

```text
{"detail":"Нотатку 1 не знайдено"} 404        GET    /notes/1
{"detail":"Нотатку 1 не знайдено"} 404        PATCH  /notes/1
{"detail":"Нотатку 1 не знайдено"} 404        DELETE /notes/1
{"detail":"Нотатку 999 не знайдено"} 404      GET    /notes/999
```

The console of Taras's `GET /notes/1` shows that SQL simply does not find a row:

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

### The owner comes from the token, not the body { #owner-from-token }

And what if Taras gets sneaky and sends `owner_id` himself? The title `Моя нотатка` means "My note":

```text
$ curl -s -X POST -H "Authorization: Bearer $TARAS" -H 'Content-Type: application/json' \
       -d '{"title":"Моя нотатка","owner_id":1}' localhost:8000/notes
{"id":5,"title":"Моя нотатка","done":false,"content":""} 201
$ python -c "import sqlite3; print(sqlite3.connect('notes.db').execute('SELECT id, title, owner_id FROM notes').fetchall())"
[..., (4, 'Купити корм коту', 2), (5, 'Моя нотатка', 2)]
```

The note is Taras's (`owner_id = 2`). `NoteCreate` has no `owner_id` field, and Pydantic **ignores** unknown fields by default. The storage sets the owner from the token. The rule: everything that concerns permissions the server takes from a **verified** source (the token), not from what the client wrote in the body. The opposite mistake, an input model that accepts "extra" fields such as `owner_id` or `is_admin`, is called mass assignment ([BOPLA](../08_security/authorization.md#bopla)).

## The trap: a cache that does not know about the owner { #cache-leak }

In [chapter 13](13_cache.md) the cache key was made of a version and the request parameters: `notes:list:v0:done=None&limit=10&search=&skip=0`. Back then the notes were shared, and the key was right. Now the same `GET /notes?limit=10` from Olena and from Taras are **different** responses. And the key?

Here is a copy of step `auth_03_owner` where the key and the version are **without** `owner_id` (as they were in chapter 13). We run it: Olena first, then Taras (`ключ без власника` means "the key without the owner"):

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

In the console, `немає (MISS)` means "not there" and `є (HIT)` means "there". Taras got Olena's notes **without any SQL**. The `WHERE owner_id = 2` filter in the storage did not even run: the cache answered first. All the authorization from the previous section was bypassed by one old optimization.

The fix is the owner in the key and a version of their own:

```python title="auth_03_owner/notes_app/cache.py (fragment)"
class NoteCache:
    def __init__(self, redis: Redis, owner_id: int) -> None:
        self.redis = redis
        self.owner_id = owner_id
        self.VERSION_KEY = f"notes:{owner_id}:version"

    def key(self, **params: object) -> str:
        version = int(self.redis.get(self.VERSION_KEY) or 0)
        return f"notes:{self.owner_id}:list:v{version}:" + urlencode(sorted(params.items()))
```

The same scenario on the real step `auth_03_owner`:

```text
== taras
[{"id":4,"title":"Купити корм коту","done":false,"content":""}]

    Redis  GET notes:1:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
    Redis  SET notes:1:list:v0:done=None&limit=10&search=&skip=0 EX 60
    Redis  GET notes:2:list:v0:done=None&limit=10&search=&skip=0 → немає (MISS)
```

A version of their own matters too: a change in Olena's notes (`INCR notes:1:version`) does not reset Taras's cache. The test `test_cache_does_not_mix_users` in the step checks exactly this scenario, and it fails if you remove `owner_id` from the key.

??? question "Think: what other data in the cache depends on the user? How do you avoid missing such a key?"
    Everything that is returned after authorization: lists, counters, a profile. A simple rule: if the response depends on `CurrentUser`, the user's identifier is **part of the key**. It is safer when the cache lives next to the filter (as here, in `NoteCache`, which is created with an `owner_id`): then forgetting the owner is harder than in a general response cache.

## Part 2. Password guessing: a limit on `/token` { #login-limit }

After chapter 15 you can call `POST /token` as many times as you like. The Argon2 hash slows guessing down to about 20 attempts per second on one core, but that is still enough to go through a dictionary of popular passwords in one night. OWASP calls this [A07 — authentication failures](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/).

You already have the solution from [chapter 14](14_rate_limit.md): the same `RateLimiter`, another key and a limit of its own:

```python title="auth_04_login_limit/notes_app/rate_limit.py (fragment)"
LOGIN_LIMIT = int(os.environ.get("LOGIN_LIMIT", "5"))
LOGIN_WINDOW = int(os.environ.get("LOGIN_WINDOW", "60"))


def limit_login(request: Request, redis: RedisDep) -> None:
    """Dependency of POST /token: more than LOGIN_LIMIT attempts in LOGIN_WINDOW s from one address → 429."""
    limiter = RateLimiter(redis, limit=LOGIN_LIMIT, window=LOGIN_WINDOW)
    client = request.client.host if request.client else "unknown"
    allowed, _, ttl = limiter.hit(client, "login")
    if not allowed:
        raise HTTPException(status_code=429, detail=f"Забагато спроб входу: ...", headers={"Retry-After": str(ttl)})
```

```python title="auth_04_login_limit/notes_app/main.py (fragment)"
app.include_router(
    auth.router,
    dependencies=[Depends(limit_login)],                    # every login attempt is counted
    responses={429: {"description": "Забагато спроб входу: зачекай Retry-After секунд"}},
)
```

`routers/auth.py` has not changed, just like the notes router in chapter 14. We run it: five wrong passwords, and the right one as the sixth:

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

The response says "Too many login attempts: no more than 5 in 60 s. Try again in 60 s.", and the last console line says "login attempts for 127.0.0.1 are used up → 429". Even the right password gets `429` inside the window: the limit counts **every** attempt, because the server cannot know in advance whether it succeeds without doing the expensive hash check. The key `rate:login:…` is separate from `rate:write:…`: the limit on note changes does not get in the way of login, and the other way round.

??? question "Think: the limit is per address. What if an attacker has a thousand addresses? And what if Olena and Taras sit behind the same office NAT?"
    A thousand addresses get around a "per address" limit, so it is complemented with a limit **per username** on failed attempts (this is how it is done in the book's news aggregator, see [chapter 24](next.md)). An office behind one NAT is the other side of it: colleagues share one limit. Behind a proxy you have to take the client's real address from `X-Forwarded-For`, but only from a trusted proxy ([proxy](../08_security/secrets_and_headers.md#proxy)).

## Rule { #rule }

> Permissions on data live in the **storage**, not in every endpoint: a query to the database always has `WHERE owner_id = <from the token>`. What is not yours is `404`, like something that does not exist. The owner comes from the token, never from the body. A cache that returns data after authorization has the user in its key. And login, like any expensive action, is limited in frequency.

## How Django does it { #django }

| What | FastAPI (this chapter) | Django + DRF |
|---|---|---|
| owner in the model | `owner_id` + `ForeignKey`, migration `0004` | `owner = models.ForeignKey(User, on_delete=models.CASCADE)` + `makemigrations` |
| "only your own" | `NoteStorage(session, owner_id)` | `get_queryset(): return Note.objects.filter(owner=self.request.user)` |
| someone else's note | `404` from the storage | `404` from `get_object_or_404` over the filtered queryset |
| owner on creation | the storage: `owner_id=self.owner_id` | `perform_create(serializer): serializer.save(owner=self.request.user)` |
| "only for logged-in users" | `CurrentUser` in the router dependencies | `permission_classes = [IsAuthenticated]` |
| "anyone may read, only the author may change" | (no groups) | your own class `IsOwnerOrReadOnly` with `has_object_permission` |
| login limit | `limit_login`, `rate:login:<адреса>` in Redis | `ScopedRateThrottle`, `throttle_scope = "login"`, `DEFAULT_THROTTLE_RATES = {"login": "5/min"}` |
| cache per user | `owner_id` in the key by hand | `cache_page` + `vary_on_cookie` / `vary_on_headers("Authorization")` |

DRF documentation: [permissions](https://www.django-rest-framework.org/api-guide/permissions/), [`ScopedRateThrottle`](https://www.django-rest-framework.org/api-guide/throttling/#scopedratethrottle). The Django book: [permissions](https://nikoriak.dev/notes_chat_app/en/07_auth_and_security/permissions_full/).

## Compared with the previous step { #diff }

`без README` means "without README".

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

Neither `routers/notes.py` nor `routers/auth.py` is in the lists.

## Try it { #try }

1. Log in as `olena` and `taras` in two `/docs` tabs (Authorize) and make sure that each sees only their own.
2. As Taras, try `PATCH /notes/1` and look at the console: which SQL went to the database?
3. Register `marta`: how many notes does she see? Why?
4. Start the server with `LOGIN_LIMIT=2 LOGIN_WINDOW=10` and check that after 10 seconds login works again.
5. Remove `owner_id` from the key in `cache.py` and run `pytest -q`: which test fails and what does it say?

## Check yourself { #questions }

??? question "Why is the “is this note mine” check done in the storage and not in the endpoints?"
    One place for the rule: all present and future endpoints get it through `StorageDep`, and none of them can "forget" the check. The router did not even change.

??? question "Taras does `GET /notes/1` on Olena's note. Why `404` and not `403`?"
    `403` would confirm that note 1 exists. `404` is the same for someone else's and non-existent: the response tells you nothing. This is protection against BOLA/IDOR.

??? question "Taras sent `{"title": "…", "owner_id": 1}`. Whose note will it be and why?"
    Taras's. `NoteCreate` has no `owner_id` field, Pydantic ignores it, and the storage sets `owner_id` from the token.

??? question "Why did the list cache from chapter 13 become dangerous after chapter 16, and how was it fixed?"
    The key did not depend on the user: the same parameters gave the same key, and Taras got Olena's list from the cache without any SQL. Now `owner_id` is part of the key and of the version.

??? question "Why does the login limit count successful attempts too?"
    So that it does not depend on the result of the expensive check and does not hint which attempt succeeded. Five attempts a minute are enough for a person; for a guessing script they are not.

## What's next { #next }

**Growth point.** The notes are now a real little service with users. But does all of it really work, and will it keep working after the next change? We will sort the tests into layers, override dependencies, measure coverage and hand it all to a pipeline: [chapter 17](17_testing.md).

Documentation: [OWASP API1:2023 BOLA](https://owasp.org/API-Security/editions/2023/en/0xa1-broken-object-level-authorization/), [OWASP A01](https://owasp.org/Top10/A01_2021-Broken_Access_Control/), [OWASP A07](https://owasp.org/Top10/A07_2021-Identification_and_Authentication_Failures/), [FastAPI: current user](https://fastapi.tiangolo.com/tutorial/security/get-current-user/), [DRF: permissions](https://www.django-rest-framework.org/api-guide/permissions/).
