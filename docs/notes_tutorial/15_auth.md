---
title: "FastAPI JWT: вхід за паролем і токеном на прикладі"
description: "Вхід у FastAPI на прикладі: реєстрація, хеш пароля Argon2, POST /token за стандартом OAuth2, JWT-токен, залежність get_current_user і відповідь 401."
---

# FastAPI JWT: вхід за паролем і токеном на прикладі { #auth }

**Коротко.** Користувач один раз надсилає логін і пароль на `POST /token`, сервер звіряє хеш пароля й видає підписаний JWT з терміном дії. Далі клієнт додає цей токен у заголовок `Authorization: Bearer`, а залежність `get_current_user` перевіряє його й знаходить користувача.

> Маршрут [«Zero to Hero: нотатки»](index.md) · розділ 15 з 24 · [← 14. Rate limiting: помилка 429](14_rate_limit.md) · [16. Права: лише свої дані →](16_owner.md)
> Код: [`auth_01_users`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_01_users) — користувачі й паролі, [`auth_02_token`](https://github.com/NikoriakViktor/news_hub/tree/main/examples/notes_api/auth_02_token) — вхід і JWT; головне: [`security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/security.py), [`routers/auth.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/routers/auth.py), [`dependencies.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/notes_api/auth_02_token/notes_app/dependencies.py).
> Теорія: [Паролі](../08_security/passwords.md), [Автентифікація](../08_security/authentication.md), [Секрети і заголовки](../08_security/secrets_and_headers.md#secrets).

> **Що ти винесеш з цього розділу.** Ти зрозумієш, чим «хто ти» (автентифікація) відрізняється від «що тобі можна» (авторизація). Ти збережеш пароль так, що навіть з копією бази його не прочитати: хеш Argon2 із сіллю. Ти зробиш вхід за стандартом OAuth2 — `POST /token` **формою**, — видаси JWT і розбереш його на частини власноруч. Ти напишеш залежність `get_current_user`, яка перетворює заголовок `Authorization: Bearer …` на користувача, і побачиш, як FastAPI сам відповідає `401`. І весь час — поруч Django, де половина цього вже вбудована.

## Де ми зараз { #where }

Після [розділу 14](14_rate_limit.md) API нотаток уміє багато: база з міграціями, middleware з номером і часом запиту, кеш у Redis, ліміт змін. Але воно не знає, **хто** робить запит. Кожен, хто знає адресу, бачить і змінює все.

## Історія: «будь-хто бачить мої нотатки» { #story }

Тарас показує застосунок другові. Друг відкриває `GET /notes` у браузері — і бачить нотатку Тараса «Купити корм коту», а заразом і всі нотатки Дмитра. Друг для жарту робить `DELETE /notes/2`. Нотатка зникла.

— Мені потрібен вхід, — каже Тарас. — Як у Django: логін, пароль, і далі я бачу лише своє.

Дмитро розкладає задачу на дві:

1. **Хто ти?** Довести, що запит робить саме Тарас, — це **автентифікація** (authentication). Цей розділ.
2. **Що тобі можна?** Тарас бачить і змінює лише свої нотатки — це **авторизація** (authorization). [Розділ 16](16_owner.md).

??? question "Подумай: Тарас пропонує просто надсилати в кожному запиті `?user=taras`. Чому це не автентифікація?"
    Бо це **заява**, а не **доказ**. Будь-хто може написати `?user=taras`. Автентифікація — це перевірка того, що клієнт знає щось, що знає лише Тарас (пароль), або має щось, що сервер видав лише Тарасу (підписаний токен).

## Ідея: перепустка на прохідній { #idea }

Великий завод. На прохідній охоронець перевіряє паспорт — **один раз** — і видає пластикову перепустку з фото, прізвищем і датою, до якої вона дійсна. Далі ти ходиш цехами з перепусткою: кожен майстер дивиться на неї, а паспорт більше не питає.

- **Паспорт** — логін і пароль. Показуєш один раз: `POST /token`.
- **Перепустка** — токен (JWT). Носиш у кожному запиті: `Authorization: Bearer <токен>`.
- **Голограма на перепустці** — підпис токена. Підробити перепустку можна, але без голограми її не приймуть.
- **Дата на перепустці** — `exp`: після неї перепустка недійсна, треба знову на прохідну.
- **Охоронець не тримає твій паспорт у шухляді** — сервер не зберігає пароль, лише його відбиток (хеш).

## Частина 1. Паролі: зберігаємо відбиток, не пароль { #passwords }

### Чому не пароль { #why-hash }

Таблицю `users` хтось колись прочитає: помилка в коді, викрадена резервна копія, адмін з надто широким доступом. Якщо там паролі — зловмисник отримує ключі не лише від нотаток, а й від пошти, бо люди повторюють паролі.

Тому зберігаємо **хеш** — результат функції, яку легко порахувати від пароля, але неможливо повернути назад. Під час входу сервер хешує введений пароль і порівнює хеші.

Два уточнення роблять хеш справді безпечним:

- **Сіль** — випадкові байти, свої для кожного пароля. Однаковий пароль у двох людей дає **різні** хеші; таблиці заздалегідь порахованих хешів не допомагають.
- **Повільність** — хеш пароля навмисно рахується довго (десятки мілісекунд) і з'їдає пам'ять. Для одного входу це непомітно, а перебір мільйонів паролів стає дуже дорогим. Тому не SHA-256 (він швидкий), а спеціальні алгоритми: Argon2, bcrypt, PBKDF2.

Докладно — [Паролі: чому не SHA-256](../08_security/passwords.md#why-not-sha256), [сіль](../08_security/passwords.md#salt).

### Справжні хеші: Argon2 і Django поруч { #hash-formats }

Офіційний туторіал FastAPI радить [`pwdlib`](https://frankie567.github.io/pwdlib/) з Argon2. Django має свій вбудований `make_password` з PBKDF2. Той самий пароль `Sup3r-secret!` двічі в кожному:

```text
django A: pbkdf2_sha256$1500000$smWoHr75DMS3JwREpQ3TvF$fCNicRMWWcvefcYcMMn7Tk3qOieHcaEFyswwSqsPKvI=
django B: pbkdf2_sha256$1500000$i7yGofcPAPDwiOPe64ofmh$BTUIUvJn9KCg5P1cM8AyHpOlOGtsuU81pkGaGYrwQDY=
same? False True False
argon A: $argon2id$v=19$m=65536,t=3,p=4$6R/c0W7pjAgQVHW4/6x6xw$a+SdE0wbJstcK+kF8R7EQ1YDcQmZUhw8TjcosTikI6g
argon B: $argon2id$v=19$m=65536,t=3,p=4$N4F7zjKZYK6O/1LgcmRFAg$mAivzvANTCKo/sdbupGH4MC5i90Emoz6B1i6IJ0Gj98
same? False True False
verify ms: 49.8
```

`same? False True False` — це три перевірки: хеші A і B різні; правильний пароль підходить; `sup3r-secret!` з маленької літери — ні.

| Частина рядка | Django | Argon2 (`pwdlib`) |
|---|---|---|
| алгоритм | `pbkdf2_sha256` | `argon2id`, версія `v=19` |
| «вартість» | `1500000` ітерацій | `m=65536` (64 МБ пам'яті), `t=3` проходи, `p=4` потоки |
| сіль | `smWoHr75DMS3JwREpQ3TvF` | `6R/c0W7pjAgQVHW4/6x6xw` |
| сам хеш | останній шматок | останній шматок |

Рядок хешу містить **усе** для перевірки: алгоритм, налаштування, сіль. Тому `verify` не потребує нічого, крім пароля і цього рядка. І тому можна змінити алгоритм пізніше: старі хеші перевіряються старим, нові пишуться новим ([повторне хешування](../08_security/passwords.md#rehash)).

??? question "Подумай: `verify` триває 50 мс. Це не надто повільно для API?"
    Для **входу** — нормально: людина входить раз на годину, а 50 мс вона не помітить. Для **кожного** запиту — було б завелико. Саме тому пароль перевіряють один раз, на вході, а далі ходять з токеном, перевірка якого — мікросекунди (частина 2).

### Зміна в коді: `security.py` і таблиця `users` { #change-users }

```python title="auth_01_users/notes_app/security.py"
from pwdlib import PasswordHash

password_hash = PasswordHash.recommended()       # Argon2id з рекомендованими налаштуваннями


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    return password_hash.verify(password, hashed)
```

Нова таблиця — нова міграція `0003`: `users(id, username UNIQUE, password_hash)` і двоє перших користувачів, `olena` (Олена — мама Дмитра, вона теж веде нотатки в його застосунку) і `taras`, з паролем `Sup3r-secret!`. У таблиці — лише хеш:

```python title="auth_01_users/notes_app/tables.py (фрагмент)"
class UserRow(Base):
    """НОВЕ в кроці 1 auth. Пароля тут немає — лише його хеш."""
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)     # UNIQUE: два «olena» база не прийме
    password_hash: Mapped[str] = mapped_column(String(200))
```

Дві моделі Pydantic — вхід і вихід, як `NoteCreate` і `Note` з [розділу 3](03_writing.md):

```python title="auth_01_users/notes_app/schemas.py (фрагмент)"
class UserCreate(BaseModel):
    """Вхід для POST /users: реєстрація."""
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-z0-9_]+$")
    password: str = Field(min_length=8, max_length=128)


class User(BaseModel):
    """Вихід: користувач, як його бачить клієнт. Пароля і хешу тут немає — їх не віддаємо НІКОЛИ."""
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
```

Ендпоінт реєстрації `POST /users` перевіряє, чи ім'я вільне, і зберігає хеш (`UserStorage.create`):

```text
$ curl -s -X POST localhost:8000/users -H 'Content-Type: application/json' \
       -d '{"username":"marta","password":"Marta-pass-2026"}'
{"id":3,"username":"marta"}

$ curl -s -X POST localhost:8000/users -H 'Content-Type: application/json' \
       -d '{"username":"olena","password":"Sup3r-secret!"}'
{"detail":"Ім'я olena вже зайняте"}
```

### Пароль у журналі — теж витік { #log-masking }

Від [розділу 1](01_first_api.md) `request_log` друкує тіло кожного запиту. Тепер у тілі — паролі, і консоль сервера (а з нею файли логів, системи збору логів) стала б сховищем паролів відкритим текстом. Тому в кроці `auth_01_users` журнал замінює значення полів з `password` у назві на `***` — і в JSON, і у формі. Справжня консоль:

```text
──► POST /users   тіло: {"username": "marta", "password": "***"}
    ендпоінт register(username='marta')
──► POST /token   тіло: username=olena&password=***
    ендпоінт login(username='olena')
```

І сам ендпоінт пише в журнал лише `username`, а не всю модель `UserCreate`. Детальніше — [що не писати в логи](../08_security/secrets_and_headers.md#logging).

## Частина 2. Вхід: токен замість пароля в кожному запиті { #token }

### Стандарт OAuth2 «password»: форма, не JSON { #password-flow }

FastAPI дає готові шматки стандарту OAuth2 (схема «password»): клієнт надсилає `username` і `password` на `POST /token` **формою** (`application/x-www-form-urlencoded`), а у відповідь отримує `{"access_token": "...", "token_type": "bearer"}`. Саме так працює кнопка **Authorize** у `/docs`.

```python title="auth_02_token/notes_app/routers/auth.py (фрагмент)"
@router.post("/token", summary="Увійти: отримати токен",
             responses={401: {"description": "Невірне ім'я або пароль"}})
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()], users: UserStorageDep) -> Token:
    """Перевіряє пароль за хешем і видає access-токен на ACCESS_TOKEN_MINUTES хвилин."""
    log_step("ендпоінт login", username=form.username)
    row = users.get_by_username(form.username)
    # Немає користувача — все одно рахуємо хеш (DUMMY_HASH), щоб час відповіді не видав, що імені немає
    password_ok = verify_password(form.password, row.password_hash if row else DUMMY_HASH)
    if row is None or not password_ok:
        raise HTTPException(status_code=401, detail="Невірне ім'я або пароль",
                            headers={"WWW-Authenticate": "Bearer"})
    return Token(access_token=create_access_token(row.username))
```

`OAuth2PasswordRequestForm` — клас-залежність з полями форми `username`, `password` (і необов'язковими `scope`, `client_id`). Для форм потрібен пакет `python-multipart` — він у `requirements.txt`.

Відповіді:

```text
$ curl -s -X POST localhost:8000/token -H 'Content-Type: application/json' \
       -d '{"username":"olena","password":"Sup3r-secret!"}'
{"detail":[{"type":"missing","loc":["body","username"],"msg":"Field required","input":null},{"type":"missing","loc":["body","password"],"msg":"Field required","input":null}]}

$ curl -s -X POST localhost:8000/token -d username=olena -d 'password=Sup3r-secret!'
{"access_token":"eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJvbGVuYSIsImV4cCI6MTc5NzU5Mjk1MX0.6zY-TDv20zmiw5vE7iVVFXPV_GcuT9tJuaYDIWu0V5c","token_type":"bearer"}
```

JSON — `422`: полів форми FastAPI не знайшов. `curl -d` надсилає саме форму. У `requests` різниця та сама, що й у [розділі 3](03_writing.md): `data={...}` — форма, `json={...}` — JSON.

??? question "Подумай: чому `POST /token`, а не `GET /token?username=olena&password=...`?"
    Адреса з рядком запиту потрапляє в журнали серверів і проксі, в історію браузера, у заголовок `Referer`. Пароль у ній — це пароль у десятках місць, яких ти не контролюєш. Тіло `POST` туди не пишеться (а наш власний журнал ми щойно навчили ховати `password`).

### Неправильний пароль і чуже ім'я — однакова відповідь { #same-answer }

```text
$ curl -s -X POST localhost:8000/token -d username=olena -d 'password=sup3r-secret!'
{"detail":"Невірне ім'я або пароль"}
$ curl -s -X POST localhost:8000/token -d username=nobody -d 'password=Sup3r-secret!'
{"detail":"Невірне ім'я або пароль"}
```

Якби відповіді відрізнялися («немає такого користувача» / «невірний пароль»), зловмисник спершу зібрав би список справжніх імен, а вже потім перебирав би паролі лише для них.

Але різниця буває не лише в тексті, а й у **часі**. Звідси `DUMMY_HASH`: якщо користувача немає, сервер усе одно рахує хеш. Справжні виміри (`curl -w %{time_total}`, секунди, по три спроби «olena з неправильним паролем» і «nobody»):

```text
без DUMMY_HASH (сервер одразу відповідає 401, якщо імені немає):
0.096038 0.004098
0.051749 0.003681
0.051756 0.004314

з DUMMY_HASH (крок auth_02_token):
0.115123 0.046369
0.046054 0.043460
0.045606 0.047085
```

Без `DUMMY_HASH` «nobody» відповідає за 4 мс, а справжнє ім'я — за 50 мс: за секундоміром видно, чи існує ім'я. З `DUMMY_HASH` обидва — близько 45 мс. Докладно — [перебір імен](../08_security/passwords.md#enumeration), [порівняння за сталий час](../08_security/passwords.md#constant-time).

### JWT: що всередині токена { #jwt }

Токен — три частини через крапку: `header.payload.signature`. Перші дві — це просто JSON, закодований base64url. Розкодуймо справжній токен з виводу вище:

```text
$ echo "$TOKEN" | tr '.' '\n' | head -2 | while read p; do python3 -c "import base64,sys; p=sys.argv[1]; print(base64.urlsafe_b64decode(p+'='*(-len(p)%4)).decode())" "$p"; done
{"alg":"HS256","typ":"JWT"}
{"sub":"olena","exp":1797592951}
```

- `sub` (subject) — **хто**: ім'я користувача.
- `exp` (expiration) — **до коли**: секунди від 1970 року; `1797592951` — це 2026-12-18 11:22:31 UTC, рівно 30 хвилин після входу (`ACCESS_TOKEN_MINUTES`).
- третя частина — **підпис**: HMAC-SHA256 від перших двох частин ключем `SECRET_KEY`.

**Прочитати** payload може будь-хто — тому в токен не кладуть нічого секретного. А **змінити** без ключа не вийде. Спробуймо замінити `"sub":"olena"` на `"sub":"taras"` і залишити підпис Олени:

```text
$ curl -s -i -H "Authorization: Bearer $HEADER.$FORGED_PAYLOAD.$SIGNATURE" localhost:8000/users/me
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Потрібен дійсний токен: POST /token"}
```

Сервер перерахував підпис для нового payload — не збіглося — `401`. Це «голограма» з нашої аналогії.

```python title="auth_02_token/notes_app/security.py (фрагмент)"
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-not-for-production-change-me")   # ≥ 32 байти для HS256
ALGORITHM = "HS256"
ACCESS_TOKEN_MINUTES = int(os.environ.get("ACCESS_TOKEN_MINUTES", "30"))


def create_access_token(username: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_MINUTES)
    return jwt.encode({"sub": username, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def read_token(token: str) -> str | None:
    """Ім'я з токена, якщо підпис правильний і час не вийшов; інакше None."""
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])   # перевіряє і підпис, і exp
    except jwt.InvalidTokenError:
        return None
    return payload.get("sub")
```

Три деталі, які легко пропустити:

- `algorithms=[ALGORITHM]` — **список дозволених** алгоритмів. Без нього бібліотека могла б повірити полю `alg` з токена, яке пише клієнт ([перевірки JWT](../08_security/authentication.md#jwt-checks)).
- `jwt.decode` сам перевіряє `exp`: прострочений токен — `ExpiredSignatureError`, підкласу `InvalidTokenError`.
- **Ключ** — лише зі змінної середовища, і довгий. З коротким PyJWT попереджає сам (вивід для ключа `short-key`):

    ```text
    InsecureKeyLengthWarning: The HMAC key is 9 bytes long, which is below the minimum recommended length of 32 bytes for SHA256. See RFC 7518 Section 3.2.
    ```

    Свій ключ: `python -c "import secrets; print(secrets.token_hex(32))"`. Хто знає ключ — випускає будь-які токени від імені будь-кого. Детальніше — [секрети](../08_security/secrets_and_headers.md#secrets), [слабкий секрет](../08_security/secrets_and_headers.md#weak-secret).

### Залежність «поточний користувач» { #current-user }

Тепер кожен ендпоінт має знати, хто прийшов. Знайома з [розділу 6](06_dependencies.md) річ — **залежність**:

```python title="auth_02_token/notes_app/dependencies.py (фрагмент)"
# OAuth2PasswordBearer читає заголовок "Authorization: Bearer <токен>".
# Немає заголовка → 401 одразу. tokenUrl — куди /docs надсилає логін і пароль (кнопка Authorize).
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)], users: UserStorageDep) -> User:
    """Користувач з токена. Підпис не той, час вийшов, користувача вже немає → 401."""
    username = read_token(token)
    row = users.get_by_username(username) if username else None
    if row is None:
        raise HTTPException(
            status_code=401,
            detail="Потрібен дійсний токен: POST /token",
            headers={"WWW-Authenticate": "Bearer"},          # стандарт: каже клієнту, ЯК увійти
        )
    log_step("залежність get_current_user", username=row.username)
    return User.model_validate(row)


CurrentUser = Annotated[User, Depends(get_current_user)]
```

Ланцюжок для `GET /users/me`:

```mermaid
flowchart LR
    req["GET /users/me<br>Authorization: Bearer eyJ…"] --> scheme{"oauth2_scheme:<br>заголовок є?"}
    scheme -->|ні| e401a["401 Not authenticated<br>FastAPI відповів сам"]
    scheme -->|так| read{"read_token:<br>підпис і exp?"}
    read -->|ні| e401b["401 Потрібен дійсний токен"]
    read -->|так| user{"users.get_by_username:<br>користувач є?"}
    user -->|ні| e401b
    user -->|так| ok["read_me(user) → 200"]
    class req,ok step;
    class scheme,read,user decision;
    class e401a,e401b error;
    class ok success;
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;
```

Справжня консоль — з токеном і без:

```text
──► GET /users/me
  middleware add_request_id: ДО — номер запиту 908c277a
  middleware add_process_time: ДО — запускаємо секундомір
    залежність get_session: відкрили сесію
    SQL  SELECT users.id, users.username, users.password_hash FROM users WHERE users.username = ?   параметри: ('olena',)
    залежність get_current_user(username='olena')
    ендпоінт read_me(user=User(id=1, username='olena'))
  middleware add_process_time: ПІСЛЯ — 11.1 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 200 GET /users/me · 11.4 мс

──► GET /users/me
  middleware add_request_id: ДО — номер запиту d81bf66f
  middleware add_process_time: ДО — запускаємо секундомір
  middleware add_process_time: ПІСЛЯ — 0.4 мс, дописали X-Process-Time
  middleware add_request_id: ПІСЛЯ — дописали X-Request-ID
◄── 401 GET /users/me · 0.6 мс   ← FastAPI відповів сам, наш код не викликався
```

Без заголовка `oauth2_scheme` відповів `401` ще до нашого коду: ні SQL, ні сесії. Зверни увагу: перевірка токена — це **не** хеш пароля, а підпис HMAC; 11 мс тут — переважно перший SQL-запит, а не криптографія.

### Нотатки — лише з токеном, роутер — без змін { #protect-notes }

У `main.py` залежність додано до роутера нотаток — так само, як `limit_writes` у [розділі 14](14_rate_limit.md#change-main):

```python title="auth_02_token/notes_app/main.py (фрагмент)"
app.include_router(
    notes.router,
    dependencies=[Depends(get_current_user), Depends(limit_writes)],     # спершу «хто ти», потім ліміт
    responses={401: {"description": "Немає токена або він недійсний"},
               429: {"description": "Забагато змін: зачекай стільки секунд, скільки в заголовку Retry-After"}},
)
app.include_router(users.router, dependencies=[Depends(limit_writes)])    # реєстрація — теж зміна, теж ліміт
app.include_router(auth.router)
```

```text
$ curl -si localhost:8000/notes
HTTP/1.1 401 Unauthorized
www-authenticate: Bearer
{"detail":"Not authenticated"}

$ curl -s -H "Authorization: Bearer $TOKEN" localhost:8000/users/me
{"id":1,"username":"olena"}
$ curl -s -o /dev/null -w "%{http_code}\n" -H "Authorization: Bearer $TOKEN" localhost:8000/notes
200
```

Заголовок `WWW-Authenticate: Bearer` — вимога стандарту ([RFC 6750, розділ 3](https://datatracker.ietf.org/doc/html/rfc6750#section-3)): `401` має сказати клієнту, **яким способом** входити.

У `/docs` з'явилась кнопка **Authorize** з замочком: введи `olena` / `Sup3r-secret!` — Swagger сам надішле форму на `tokenUrl="token"` і додаватиме токен до кожного запиту.

??? question "Подумай: нотатки все ще спільні — Тарас з токеном бачить нотатки Дмитра. Що ж тоді дав цей розділ?"
    Тепер сервер **знає**, хто робить запит: у кожному ендпоінті нотаток доступний `CurrentUser`. Анонімний друг Тараса вже нічого не видалить — `401`. А «кожен бачить лише своє» — це вже **авторизація**, правило про дані, і для нього потрібен власник у кожної нотатки: [розділ 16](16_owner.md).

## Результат { #result }

| Запит | Відповідь |
|---|---|
| `GET /notes` без заголовка | `401 Not authenticated`, `WWW-Authenticate: Bearer` |
| `POST /users` з новим ім'ям | `201 {"id": 3, "username": "marta"}` — без пароля і хешу |
| `POST /users` із зайнятим ім'ям | `409` |
| `POST /token` JSON-ом | `422`: полів форми немає |
| `POST /token` формою, правильний пароль | `200 {"access_token": "eyJ…", "token_type": "bearer"}` |
| `POST /token` неправильний пароль / чуже ім'я | однаковий `401` і однаковий час |
| `GET /users/me` з токеном | `200 {"id": 1, "username": "olena"}` |
| токен зі зміненим payload, прострочений, з чужим ключем | `401 Потрібен дійсний токен` |

## Правило { #rule }

> Пароль — лише як хеш із сіллю повільним алгоритмом; ні в базі, ні в журналі, ні у відповіді його немає. Пароль перевіряють **один раз** — і видають підписаний токен з терміном дії. Кожен наступний запит доводить «хто я» токеном, а залежність `get_current_user` перевіряє підпис, `exp` і що користувач ще існує.

## Як це в Django { #django }

| Що | FastAPI (цей розділ) | Django |
|---|---|---|
| таблиця користувачів | своя `UserRow`, міграція `0003` | вбудована `auth_user` з `django.contrib.auth` |
| хеш пароля | `pwdlib`, Argon2 | `make_password` / `check_password`, PBKDF2 за замовчуванням ([як Django зберігає паролі](https://docs.djangoproject.com/en/5.2/topics/auth/passwords/#how-django-stores-passwords)) |
| реєстрація | `POST /users`, `UserCreate` | `UserCreationForm` або `User.objects.create_user(...)` |
| вхід для сайту | — | сесія: `login(request, user)`, cookie `sessionid` |
| вхід для API | `POST /token` → JWT (PyJWT) | DRF + `djangorestframework-simplejwt`: `POST /api/token/` → `{"access", "refresh"}` |
| «хто прийшов» | залежність `CurrentUser` | `request.user` (заповнює `AuthenticationMiddleware` або клас автентифікації DRF) |
| без входу | `401` + `WWW-Authenticate: Bearer` | DRF: `401`, якщо перший клас автентифікації — JWT; інакше `403` |

**Сесія чи токен.** Django-сайт тримає «хто ти» на **сервері**: у cookie лише випадковий `sessionid`, а дані сесії — в базі. Вийти — видалити сесію, і все. JWT тримає «хто ти» в **самому токені**: сервер нічого не зберігає, тому токен легко перевірити на будь-якому сервері, але й «відкликати» його до `exp` важко. Звідси короткий `exp` для access-токена.

**Refresh-токен.** simplejwt видає два токени: короткий **access** (за замовчуванням 5 хв) для запитів і довгий **refresh** (1 день) лише для того, щоб отримати новий access без пароля. Викрадений access швидко «згорає», а refresh не літає в кожному запиті. У кроці `auth_02_token` — лише access на 30 хвилин: так простіше побачити саму ідею. Як додати refresh — [Автентифікація: refresh-токени](../08_security/authentication.md#refresh), [відкликання](../08_security/authentication.md#revocation).

Django-книга: [вхід і користувачі](https://nikoriak.dev/notes_chat_app/07_auth_and_security/auth_basics_full/), [JWT](https://nikoriak.dev/notes_chat_app/07_auth_and_security/jwt_tokens_full/).

## Порівняння з попереднім кроком { #diff }

```text
$ git diff --no-index --stat mw_04_rate_limit auth_01_users       (без README)
.../migrations/versions/0003_create_users_table.py | 39 ++++++++++++++++++++++
.../notes_app/dependencies.py                      | 10 +++++-
.../notes_app/main.py                              | 29 ++++++++--------
.../notes_app/request_log.py                       | 17 ++++++++--
.../notes_app/routers/users.py                     | 25 ++++++++++++++
.../notes_app/schemas.py                           | 15 +++++++++
/dev/null => auth_01_users/notes_app/security.py   | 23 +++++++++++++
.../notes_app/storage.py                           | 23 +++++++++++--
.../notes_app/tables.py                            | 19 +++++++++--
.../requirements.txt                               |  1 +
.../tests/test_main.py                             | 36 ++++++++++++++++++++
12 files changed, 218 insertions(+), 23 deletions(-)

$ git diff --no-index --stat auth_01_users auth_02_token          (без README)
.../notes_app/dependencies.py                      |  27 ++-
{auth_01_users => auth_02_token}/notes_app/main.py |  33 ++--
.../notes_app/routers/auth.py                      |  35 ++++
.../notes_app/routers/users.py                     |  11 +-
.../notes_app/schemas.py                           |   6 +
.../notes_app/security.py                          |  35 ++++
{auth_01_users => auth_02_token}/requirements.txt  |   2 +
{auth_01_users => auth_02_token}/tests/conftest.py |  14 +-
.../tests/test_main.py                             | 206 ++++++---------------
10 files changed, 200 insertions(+), 171 deletions(-)
```

`routers/notes.py` у жодному з двох списків немає: ендпоінти нотаток не змінились.

## Що спробувати { #try }

1. Зареєструй себе через `/docs`, натисни **Authorize**, увійди — і виконай `GET /users/me`.
2. Розкодуй payload свого токена командою з розділу [JWT](#jwt). Що там є, а чого немає?
3. Запусти сервер з `ACCESS_TOKEN_MINUTES=1`, отримай токен і через дві хвилини виконай `GET /users/me`.
4. Перезапусти сервер з іншим `SECRET_KEY` — і спробуй старий токен. Чому `401`?
5. Подивись у базу: `sqlite3 notes.db "SELECT username, password_hash FROM users"`.

## Перевір себе { #questions }

??? question "Чим автентифікація відрізняється від авторизації? Що з них дав цей розділ?"
    Автентифікація — «хто ти» (пароль, токен). Авторизація — «що тобі можна» (свої нотатки, права). Цей розділ дав автентифікацію: сервер знає користувача. Авторизація — у розділі 16.

??? question "Чому однаковий пароль Олени і Тараса дає різні хеші в таблиці?"
    Сіль: для кожного пароля — свої випадкові байти. Вони записані в рядку хешу, тому перевірка можлива, а збіг паролів у базі не видно.

??? question "Хтось прочитав payload токена Олени. Чим це небезпечно і чим ні?"
    Він дізнався ім'я `olena` і час `exp` — нічого секретного. Змінити payload і видати себе за іншого він не може без `SECRET_KEY`: підпис не збіжеться. Небезпечно, якщо він має **сам токен** — тоді до `exp` він ходить як Олена. Тому токен передають лише через HTTPS і роблять короткий `exp`.

??? question "Навіщо `DUMMY_HASH`, якщо текст помилки однаковий?"
    Бо відрізнявся б **час**: без нього відповідь для неіснуючого імені приходила за 4 мс замість 50 мс, і перебором можна було б зібрати список справжніх імен.

??? question "Чому `POST /token` приймає форму, а не JSON?"
    Так велить стандарт OAuth2 «password»; на нього розраховані інструменти, зокрема кнопка Authorize у `/docs`. У `requests` — `data={...}`, у `curl` — `-d`.

??? question "Чому без заголовка `Authorization` у консолі немає жодного SQL?"
    `OAuth2PasswordBearer` — перша ланка ланцюжка. Немає заголовка — він одразу кидає `401`, і `get_current_user`, сесія, сховище вже не викликаються.

## Що далі { #next }

**Точка росту.** Сервер знає, хто прийшов, — але нотатки й досі спільні. У [розділі 16](16_owner.md) кожна нотатка отримає власника, чужа стане `404`, кеш навчиться не змішувати користувачів, а `/token` — не пускати перебір паролів.

Документація: [Безпека в FastAPI](https://fastapi.tiangolo.com/uk/tutorial/security/), [перші кроки](https://fastapi.tiangolo.com/uk/tutorial/security/first-steps/), [поточний користувач](https://fastapi.tiangolo.com/uk/tutorial/security/get-current-user/), [OAuth2 з паролем](https://fastapi.tiangolo.com/uk/tutorial/security/simple-oauth2/), [хеш і JWT](https://fastapi.tiangolo.com/uk/tutorial/security/oauth2-jwt/#password-hashing); [pwdlib](https://frankie567.github.io/pwdlib/), [PyJWT: `exp`](https://pyjwt.readthedocs.io/en/stable/usage.html#expiration-time-claim-exp), [JWT — RFC 7519](https://datatracker.ietf.org/doc/html/rfc7519), [OWASP: зберігання паролів](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html); Django: [автентифікація](https://docs.djangoproject.com/en/5.2/topics/auth/default/), [simplejwt](https://django-rest-framework-simplejwt.readthedocs.io/en/latest/).
