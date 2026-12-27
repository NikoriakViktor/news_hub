---
title: "Автентифікація у FastAPI: JWT, OAuth2 і сесії"
description: "Автентифікація у FastAPI: OAuth2PasswordBearer, вхід формою, перевірка JWT, access і refresh токени, вихід, сесія в cookie, CSRF і де зберігати токен."
---

# Автентифікація у FastAPI: JWT, OAuth2 і сесії

**Коротко.** Автентифікація відповідає на питання «хто ти». Після входу сервер дає або JWT, який клієнт надсилає в заголовку `Authorization`, або сесію в cookie. JWT зручний для мобільних застосунків, але його важко відкликати до кінця строку. Для сайту в браузері простіша сесія в `HttpOnly` cookie.

> **Що ти винесеш з цього розділу.** Ти зрозумієш, як сервер «пам'ятає», хто увійшов, хоча HTTP нічого не пам'ятає. Спершу збереш токен входу на простому Python — з `base64`, `json` і `hmac` — і побачиш, що це і є JWT. Потім пройдеш шлях офіційного підручника FastAPI: токен у заголовку (`OAuth2PasswordBearer`) → поточний користувач → вхід формою → JWT і хеш пароля. Далі — те, що підручник лише згадує: що саме перевіряти в JWT, access і refresh, вихід і відкликання, сесія в cookie, CSRF, де зберігати токен у браузері, скидання пароля. Код: [`token_plain_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/token_plain_demo.py), [`auth_steps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_steps_demo.py), [`auth_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_app.py) з [`auth_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_demo.py); версії: FastAPI 0.168.1, PyJWT 2.15, pwdlib 0.4.

## Історія: сто запитів після входу { #story }

Тарас пише мобільний застосунок для нотаток Дмитра. Олена відкриває застосунок і вводить ім'я та пароль. Сервер перевіряє пароль — як саме, ти бачив у розділі [Паролі](passwords.md). Далі Олена гортає список, відкриває нотатку, править іншу: сто запитів за п'ять хвилин.

??? question "Подумай: як сервер дізнається, що ці сто запитів — від Олени? Може, просто надсилати пароль з кожним запитом?"
    Так можна (це *HTTP Basic*: ім'я й пароль у заголовку кожного запиту), але погано:

    - сто запитів — сто шансів перехопити пароль, а пароль Олени, найімовірніше, підходить і до її пошти;
    - кожна перевірка — повільний bcrypt чи Argon2 (~0,2 с). Сто запитів — 20 секунд процесора лише на те, щоб знову й знову переконатися, що це Олена;
    - застосунок мусить зберігати пароль на телефоні.

    Тому пароль перевіряють **один раз**, а натомість видають щось інше — короткоживуче і таке, що його не шкода втратити.

HTTP не пам'ятає попередніх запитів: кожен запит для сервера — новий. Після входу клієнт отримує **посвідчення**: ідентифікатор сесії в cookie або токен у заголовку. Цей розділ — про те, як ці посвідчення влаштовані.

Якщо ти прийшов із запитанням «JWT чи REST API», почни з [короткої сторінки про різницю](jwt_vs_rest_api.md). Автентифікація відповідає на питання **«хто ти»**. Що цій людині можна — авторизація, [наступна сторінка](authorization.md).

## Ідея простими словами { #idea }

Дві побутові картинки:

- **Номерок у гардеробі** — це *сесія*. На номерку лише число, саме по собі воно нічого не означає. Пальто лежить у гардеробі, а гардеробник шукає його за номером. Загубив номерок — гардеробник просто «забуде» цей номер, і ним уже нічого не отримаєш.
- **Пропуск з печаткою** — це *токен* (JWT). На пропуску написано все: ім'я, до якого числа діє. Охоронець ні в кого не питає — дивиться на печатку. Підробити печатку не можна, а прочитати пропуск може будь-хто. Але й «відкликати» пропуск, що вже на руках, непросто: охоронцю треба мати список вкрадених.

Обидва варіанти — *пред'явницькі* (bearer): хто має номерок чи пропуск, того й вважають власником.

## Спершу — простий Python { #plain-python }

Зробімо «пропуск» самі, лише зі стандартною бібліотекою. Спочатку найнаївніше: токен — це ім'я користувача.

```python title="token_plain_demo.py (фрагмент)"
sessions = {"olena": "olena"}                     # сервер видав Олені токен "olena"


def who_naive(token: str) -> str | None:
    return sessions.get(token)
```

```text
--- 1. «токен» = ім'я користувача
   токен Олени 'olena'  → olena
   зловмисник пише 'olena' сам → olena
```

??? question "Подумай: що зламалося?"
    Токен, який будь-хто може **вгадати чи написати сам**, нічого не доводить. Зловмиснику не потрібен пароль Олени — досить знати її ім'я. Потрібна «печатка», яку може поставити лише сервер.

Печатка — це **HMAC**: підпис, який рахують від даних і секретного ключа сервера (`hmac.new(ключ, дані, sha256)`). Без ключа правильний підпис не порахувати. Складемо токен з трьох частин: заголовок, дані (*payload*) і підпис, кожна — в `base64url` (base64 без символів, що ламають URL):

```python title="token_plain_demo.py (фрагмент)"
def sign(payload: dict) -> str:
    header = b64(to_json({"alg": "HS256", "typ": "JWT"}))
    body = b64(to_json(payload))
    signature = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    return f"{header}.{body}.{b64(signature)}"


def verify(token: str) -> dict | None:
    header, body, signature = token.split(".")
    expected = hmac.new(DEMO_KEY, f"{header}.{body}".encode(), hashlib.sha256).digest()
    if not hmac.compare_digest(unb64(signature), expected):
        return None                                # підпис не збігся — токен підроблено
    return json.loads(unb64(body))
```

```text
--- 2. підписаний токен: header.payload.signature
   токен: eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJ… | частин: 3
   verify(токен) → {'sub': 'olena', 'role': 'user'}
--- 3. payload читає будь-хто, а змінити не може
   base64 без ключа → {'sub': 'olena', 'role': 'user'}
   role=admin, старий підпис → None
```

??? question "Подумай: зловмисник прочитав payload без ключа. Отже, він може змінити `role` на `admin`?"
    Змінити — так, а пройти перевірку — ні: підпис рахувався від старого payload, і `verify` повертає `None`. Base64 — це не шифрування, а лише запис байтів буквами. Тому в токен не кладуть нічого секретного, а захищає його **підпис**.

Ще дві речі, які видно лише після запуску:

```text
--- 4. без строку дії токен живе вічно
   токен річної давнини → True
--- 5. це і є JWT: PyJWT читає наш саморобний токен
   jwt.decode(наш токен) → {'sub': 'olena', 'role': 'user'}
   jwt.encode(той самий payload) == наш: True
```

Наш саморобний токен байт у байт збігся з тим, що випускає бібліотека PyJWT. **JWT** (JSON Web Token, RFC 7519) — це саме він: `base64url(header).base64url(payload).base64url(HMAC)`.

??? question "Подумай: що болить у саморобному варіанті, якщо він уже збігається з JWT?"
    - **Немає строку дії.** Токен річної давнини досі дійсний; украдений токен діятиме вічно. Потрібне поле `exp` і його перевірка.
    - **Перевірки пишемо самі.** Алгоритм із заголовка, обов'язкові поля, допуск на годинники — кожну легко забути.
    - **Немає зв'язку з HTTP.** Хтось має дістати токен із заголовка, відповісти `401` з правильним `WWW-Authenticate`, описати це в `/docs`.

    Першу й другу проблеми бере на себе PyJWT, третю — FastAPI.

## Проблема { #problem }

Надсилати пароль з кожним запитом (HTTP Basic) — це сто шансів його перехопити і сто повільних перевірок bcrypt. Тому після входу клієнт отримує **щось інше**: ідентифікатор сесії в cookie або токен у заголовку. Обидва способи працюють, але по-різному відповідають на важкі питання:

- як вийти й як відкликати вкрадений токен;
- де зберігати посвідчення в браузері;
- від чого захищає CSRF;
- і чому `OAuth2PasswordBearer` у FastAPI сам нічого не перевіряє.

## Ментальна модель { #mental-model }

```mermaid
flowchart LR
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    L["вхід:<br>ім'я + пароль"] --> Q{"що видати?"}
    Q -- "сесію" --> S["cookie sid=<випадковий рядок><br>дані — на сервері"]
    Q -- "токен" --> T["JWT header.payload.signature<br>дані — у самому токені"]
    S --> SR["кожен запит: браузер<br>сам додає cookie"]
    T --> TR["кожен запит: клієнт<br>сам ставить Authorization"]
    SR --> SC["сервер шукає sid<br>у сховищі"]
    TR --> TC["сервер перевіряє<br>підпис і exp"]

    class L,SR,TR step
    class Q decision
    class S,T,SC,TC success
```

| | Сесія (cookie) | JWT (Bearer) |
|---|---|---|
| Де «я увійшов» | випадковий ідентифікатор у cookie, дані — на сервері | усе в самому токені, підписаному секретом |
| Хто надсилає | браузер сам, з кожним запитом на свій сайт | клієнт явно, заголовком `Authorization: Bearer …` |
| CSRF | **потрібен захист**: браузер додає cookie і до запиту з чужого сайту | не потрібен: заголовок браузер сам не додає |
| Вийти, відкликати | видалити запис на сервері — миттєво | токен діє до `exp`; відкликання — це знову стан на сервері |
| Сервер зберігає | кожну сесію | нічого (поки не потрібне відкликання) |
| Кому | сайт у браузері на тому самому домені | мобільний застосунок, скрипт, бот, інший сервіс, SPA на іншому домені |

Обидва способи — «пред'явник отримує доступ» (bearer): хто має cookie чи токен, той і користувач. Тому їх однаково бережуть від крадіжки.

Тарас пише мобільний застосунок, тож далі — шлях з токеном, у тому порядку, що й [підручник FastAPI](https://fastapi.tiangolo.com/tutorial/security/). Сесія в cookie — [нижче](#session).

## Крок 1. Токен у заголовку: `OAuth2PasswordBearer` { #oauth2-password-bearer }

Найменший можливий захищений ендпоінт. [`auth_steps_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_steps_demo.py):

```python title="auth_steps_demo.py, крок 1"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


@step1.get("/items")
def read_items(token: Annotated[str, Depends(oauth2_scheme)]) -> dict[str, str]:
    return {"token": token}
```

`oauth2_scheme` — це залежність (як у розділі [Залежності](../03_fastapi_core/dependencies.md)). FastAPI викличе її перед ендпоінтом і передасть результат у `token`.

??? question "Подумай: що поверне `GET /items` з заголовком `Authorization: Bearer not-a-token-at-all`?"
    `200` — і сам рядок:

    ```text
    --- крок 1. OAuth2PasswordBearer лише читає заголовок
       GET /items без заголовка               → 401 {'detail': 'Not authenticated'} | WWW-Authenticate: Bearer
       GET /items, Bearer abc                 → 200 {'token': 'abc'}
       GET /items, Bearer not-a-token-at-all  → 200 {'token': 'not-a-token-at-all'}
    ```

    `OAuth2PasswordBearer` перевіряє лише одне: чи **є** заголовок `Authorization: Bearer …`. Що всередині — справжній токен чи сміття — він не знає.

Той самий результат у більшому прикладі [`auth_app.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security/auth_app.py) — там у `/docs` видно, що FastAPI описав схему в OpenAPI:

```text
--- 1. OAuth2PasswordBearer в OpenAPI
   {'OAuth2PasswordBearer': {'type': 'oauth2', 'flows': {'password': {'scopes': {}, 'tokenUrl': 'token'}}}}
--- 2. без токена і вхід формою
   GET /me без токена                 → 401 {'detail': 'Not authenticated'} WWW-Authenticate: Bearer
```

- **`OAuth2PasswordBearer` лише читає заголовок.** Немає `Authorization: Bearer …` — `401 Not authenticated` з `WWW-Authenticate: Bearer`. Є — повертає рядок токена **як є**: підроблений, прострочений, будь-який. Перевіряє його ваш код (`decode` нижче).
- **Він описує схему для OpenAPI.** У `/docs` з'являється кнопка **Authorize** з формою логіна, яка надсилає `POST tokenUrl`.
- **Назва вводить в оману.** Це не «OAuth2-сервер» і не вхід через Google: з усього OAuth2 (стандарт RFC 6749 про видачу доступу) тут лише формат запиту за токеном і заголовок `Bearer`.

Альтернатива — `HTTPBearer`: те саме читання заголовка, без форми входу. Ендпоінт входу тоді звичайний, з JSON, а в `/docs` у **Authorize** вставляють готовий токен. Так зроблено в News Hub ([нижче](#news-hub)).

| | `OAuth2PasswordBearer(tokenUrl=...)` | `HTTPBearer()` | `APIKeyHeader(name=...)` |
|---|---|---|---|
| читає | `Authorization: Bearer <t>` | `Authorization: Bearer <t>` | будь-який заголовок, `X-API-Key` |
| немає заголовка | `401` + `WWW-Authenticate: Bearer` | `401` (`auto_error=False` — `None`) | `401` (`auto_error=False` — `None`) |
| **Authorize** у `/docs` | форма логіна → `tokenUrl` | поле для токена | поле для ключа |
| scopes в OpenAPI | так | ні | ні |

## Крок 2. Поточний користувач { #current-user }

Ендпоінтам потрібен не рядок токена, а **користувач**. Додамо ще одну залежність, яка сама залежить від `oauth2_scheme`:

```python title="auth_steps_demo.py, крок 2"
class User(BaseModel):
    username: str
    full_name: str | None = None
    disabled: bool = False


def fake_decode_token(token: str) -> User:
    return User(username=token + "fakedecoded", full_name="Олена Коваль")


def get_current_user_step2(token: Annotated[str, Depends(oauth2_scheme)]) -> User:
    return fake_decode_token(token)


@step2.get("/users/me")
def read_me_step2(current_user: Annotated[User, Depends(get_current_user_step2)]) -> User:
    return current_user
```

```text
--- крок 2. get_current_user: з токена — користувач
   GET /users/me, Bearer olena            → 200 {'username': 'olenafakedecoded', 'full_name': 'Олена Коваль', 'disabled': False}
```

??? question "Подумай: що тут уже добре, хоча «декодування» фейкове?"
    Структура. Ланцюжок «заголовок → токен → користувач» живе в одному місці, а ендпоінт просто просить `User`. Коли фейкове декодування зміниться на справжнє (крок 4), жоден ендпоінт не зміниться. Щоб не повторювати `Annotated[User, Depends(...)]` у кожному ендпоінті, роблять псевдонім: `CurrentUserDep = Annotated[User, Depends(get_current_user)]`.

## Крок 3. Вхід формою: `OAuth2PasswordRequestForm` { #password-form }

Тепер — звідки клієнт бере токен. FastAPI дає готову модель форми входу:

```python title="auth_steps_demo.py, крок 3 (фрагмент)"
@step3.post("/token")
def login_step3(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> dict[str, str]:
    user = fake_users_db.get(form_data.username)
    if user is None or fake_hash_password(form_data.password) != user.hashed_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Incorrect username or password")
    return {"access_token": user.username, "token_type": "bearer"}


def get_current_active_user_step3(current_user: Annotated[User, Depends(get_current_user_step3)]) -> User:
    if current_user.disabled:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Inactive user")
    return current_user
```

```text
--- крок 3. вхід формою; токен = ім'я
   POST /token olena + пароль             → 200 {'access_token': 'olena', 'token_type': 'bearer'}
   POST /token olena + чужий пароль       → 400 {'detail': 'Incorrect username or password'}
   GET /users/me, Bearer olena            → 200 {'username': 'olena', 'full_name': 'Олена Коваль', 'disabled': False}
   GET /users/me, Bearer taras (вимкнений) → 400 {'detail': 'Inactive user'}
   у базі лежить: fakehashedtaras-pw
```

Тут три нові речі:

- **`OAuth2PasswordRequestForm` — форма, не JSON.** Так вимагає потік «password» з OAuth2 (RFC 6749): `application/x-www-form-urlencoded` з полями `username`, `password`, `scope`. Потрібен пакет `python-multipart`. JSON дає `422`:

    ```text
       POST /token, JSON замість форми    → 422 {'detail': [{'type': 'missing', 'loc': ['body', 'username'], 'msg': 'Field required', 'input': None}, {'type': 'missing', 'loc': ['body', 'password'], 'msg': 'Field required', 'input': None}]}
       POST /token, чужий пароль          → 401 {'detail': "неправильне ім'я або пароль"}
    ```

- **Відповідь `{"access_token": ..., "token_type": "bearer"}`** — саме такої форми чекає кнопка **Authorize** у `/docs`.
- **Залежність від залежності.** `get_current_active_user_step3` бере користувача з `get_current_user_step3` і додає своє правило: вимкнений акаунт — `400 Inactive user`.

??? question "Подумай: цей код повторює підручник FastAPI, і він працює. Що в ньому не можна переносити в справжній застосунок?"
    Два місця, і обидва ти вже бачив:

    1. **Токен = ім'я.** Рядок `GET /users/me, Bearer olena → 200` не потребував входу: будь-хто напише `Bearer olena` сам. Це перша проблема з [простого Python](#plain-python).
    2. **«Хеш» `fakehashed + пароль`.** У базі лежить `fakehashedtaras-pw` — пароль читається без зусиль. Правильне зберігання — у розділі [Паролі](passwords.md).

    Підручник FastAPI сам каже, що цей крок — лише щоб показати структуру; виправляє його наступний.

!!! tip "Інтерактивна схема"
    [Вхід адміна: bcrypt → JWT → захищений ендпоінт](../interactive/jwt_admin_flow.html){ target=_blank }

## Крок 4. JWT і хеш пароля { #step-jwt }

Замінимо обидві «заглушки»: токен — на підписаний JWT, `fakehashed` — на Argon2id через `pwdlib` (саме так тепер робить підручник FastAPI; чому не passlib — [Паролі: бібліотеки](passwords.md#pwdlib)).

```python title="auth_steps_demo.py, крок 4 (фрагмент)"
password_hash = PasswordHash.recommended()                          # Argon2id
DUMMY_HASH = password_hash.hash("dummypassword")                    # для невідомих імен — той самий час


def authenticate_user(username: str, password: str) -> UserInDB | None:
    user = users_db.get(username)
    if user is None:
        password_hash.verify(password, DUMMY_HASH)                  # хеш рахується завжди
        return None
    if not password_hash.verify(password, user.hashed_password):
        return None
    return user


def create_access_token(data: dict, expires_delta: timedelta) -> str:
    to_encode = data | {"exp": datetime.now(timezone.utc) + expires_delta}
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(token: Annotated[str, Depends(oauth2_scheme)]) -> UserInDB:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.InvalidTokenError:
        raise credentials_exception from None
    user = users_db.get(payload.get("sub", ""))
    if user is None:
        raise credentials_exception
    return user


CurrentUserDep = Annotated[UserInDB, Depends(get_current_user)]


@step4.post("/token")
def login(form_data: Annotated[OAuth2PasswordRequestForm, Depends()]) -> Token:
    user = authenticate_user(form_data.username, form_data.password)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Incorrect username or password",
                            headers={"WWW-Authenticate": "Bearer"})
    access_token = create_access_token({"sub": user.username}, timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES))
    return Token(access_token=access_token, token_type="bearer")


@step4.get("/users/me", response_model=User)
def read_me(current_user: CurrentUserDep) -> UserInDB:
    return current_user
```

- **`sub`** (subject — «про кого токен») — стандартне поле JWT для ідентифікатора користувача; **`exp`** (expiration) — час, після якого токен недійсний. PyJWT перевіряє `exp` сам.
- **`DUMMY_HASH`** — той самий прийом, що в [Паролях](passwords.md#enumeration): для невідомого імені хеш теж рахується, і за часом не видно, хто зареєстрований.
- **`response_model=User`** при `-> UserInDB` — фільтр на виході: `hashed_password` у відповідь не потрапить ([Модель відповіді](../03_fastapi_core/responses_and_errors.md#response-model)).

??? question "Подумай: які з цих запитів пройдуть — `Bearer olena`, токен, підписаний іншим ключем, токен, що прострочився хвилину тому?"
    Жоден:

    ```text
    --- крок 4. JWT і хеш пароля
       хеш у базі: $argon2id$v=19$m=65536,t=3,p=4$…
       POST /token olena + пароль             → 200 token_type=bearer, токен eyJhbGciOiJIUzI1NiIs…
       GET /users/me з JWT                    → 200 {'username': 'olena', 'full_name': 'Олена Коваль', 'disabled': False}
       GET /users/me, Bearer olena            → 401 {'detail': 'Could not validate credentials'}
       GET /users/me, чужий ключ підпису      → 401 {'detail': 'Could not validate credentials'}
       GET /users/me, прострочений            → 401 {'detail': 'Could not validate credentials'}
       POST /token nobody                     → 401 {'detail': 'Incorrect username or password'}
    ```

    `Bearer olena` — не JWT зовсім; чужий ключ — підпис не збігся; прострочений — `exp` у минулому. Усі три PyJWT відкинув винятком `InvalidTokenError` (прострочений — його підкласом `ExpiredSignatureError`), а `get_current_user` перетворив виняток на `401`.

На цьому підручник FastAPI закінчує основну частину (далі в ньому — scopes, вони в [Авторизації](authorization.md#scopes)). Справжньому застосунку потрібно більше: що ще перевіряти в токені, як вийти, що робити з довгими сесіями. Далі — саме це, на більшому прикладі `auth_app.py`.

## Що перевірити в JWT { #jwt-checks }

JWT — `header.payload.signature`, кожна частина в base64url. **Payload не зашифрований** — ти бачив це в [простому Python](#plain-python):

```text
   header  без ключа: {'alg': 'HS256', 'typ': 'JWT'}
   payload без ключа: {'sub': 'olena', 'type': 'access', 'ver': 0} | живе 300 с
   GET /me з access                   → 200 {'user': 'olena', 'jti': '0872192a'}
   GET /me з refresh замість access   → 401 {'detail': 'потрібен access-токен'}
```

Прочитати payload може будь-хто — без ключа, просто base64. Тому в токен не кладуть нічого секретного: ні пароля, ні email, якщо його не можна показувати. Захищає токен **підпис**: змінити payload і отримати правильний підпис без секрету неможливо.

Функція `decode` з `auth_app.py` перевіряє більше, ніж крок 4 підручника:

```python title="auth_app.py (фрагмент)"
def decode(token: str, expected_type: str) -> dict[str, Any]:
    try:
        claims = jwt.decode(token, secret, algorithms=[ALGORITHM],
                            options={"require": ["exp", "sub", "jti", "type"]})
    except jwt.ExpiredSignatureError as error:
        raise unauthorized("токен прострочений") from error
    except jwt.InvalidTokenError as error:
        raise unauthorized("недійсний токен") from error
    if claims["type"] != expected_type:
        raise unauthorized(f"потрібен {expected_type}-токен")
    ...
```

Поля payload називають *claims* («твердження»): `sub`, `exp`, `jti` (унікальний id токена), `iat` (коли випущено) і свої.

| Що | Навіщо | Якщо забути |
|---|---|---|
| `algorithms=["HS256"]` — список з коду | приймати лише свій алгоритм | `alg: none` чи підміна алгоритму ([крок 8](../tutorials/08_security/admin_jwt.md#result)) |
| `require: ["exp", ...]` | токен без `exp` — безстроковий | украдений токен діє вічно |
| `type` (свій claim) | refresh, reset і access підписані тим самим ключем | refresh-токен (7 днів) працює як access |
| `aud`, `iss` (`audience=`, `issuer=`) | токен одного сервісу не приймається іншим | спільний ключ — токен «адмінки» підходить до API |
| `leeway` | розбіжність годинників між серверами | див. нижче |

??? question "Подумай: крок 4 підручника не вимагав `exp` через `require`. Але ж `create_access_token` завжди його ставить. Навіщо `require`?"
    PyJWT перевіряє `exp`, **якщо він є**. Токен без `exp` пройде як безстроковий. Свій код завжди ставить `exp` — але токен могли випустити інший сервіс з тим самим ключем, старий код, тест чи скрипт налагодження. `require` перетворює «ми завжди ставимо» на «ми завжди вимагаємо».

```text
--- 5. строк дії і leeway
   прострочений на 10 с, leeway= 0 → ExpiredSignatureError
   прострочений на 10 с, leeway=30 → прийнято
```

`leeway=30` — допуск на годинники, що розійшлися на кілька секунд. Великий `leeway` продовжує життя кожного токена на стільки ж.

### Покроково: `current_claims` на одному запиті { #trace }

`GET /me` з `Authorization: Bearer <access>` у прикладі:

```mermaid
flowchart TD
    classDef step     fill:#eceff1,stroke:#546e7a,stroke-width:1px,color:#1a1a1a;
    classDef decision fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#1a1a1a;
    classDef success  fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,color:#1a1a1a;
    classDef error    fill:#ffebee,stroke:#c62828,stroke-width:3px,color:#1a1a1a;
    classDef warning  fill:#fff8e1,stroke:#e65100,stroke-width:2px,color:#1a1a1a;

    subgraph S1 ["1. OAuth2PasswordBearer"]
        direction LR
        a1{"Authorization:<br>Bearer є?"} -- "ні" --> a2["401 Not authenticated"]
        a1 -- "так" --> a3["рядок токена"]
    end
    subgraph S2 ["2. jwt.decode"]
        direction LR
        b1{"HS256 і підпис<br>збігається?"} -- "ні" --> b2["401 недійсний токен"]
        b1 -- "так" --> b3{"exp у майбутньому?<br>exp, sub, jti, type є?"}
        b3 -- "ні" --> b4["401 прострочений<br>або недійсний"]
    end
    subgraph S3 ["3. свої правила"]
        direction LR
        c1{"type = access?"} -- "ні" --> c2["401 потрібен<br>access-токен"]
        c1 -- "так" --> c3{"ver = token_version?<br>fam не відкликано?"}
        c3 -- "ні" --> c4["401 відкликано"]
        c3 -- "так" --> c5["claims → ендпоінт<br>200 user: olena"]
    end
    S1 --> S2 --> S3

    class a3 step
    class a1,b1,b3,c1,c3 decision
    class a2,b2,b4,c2,c4 error
    class c5 success
```

Кроки 1–2 — бібліотеки; крок 3 — те, чого JWT сам не знає. Як тільки з'являється крок 3, сервер знову має стан — і це нормально.

## Access і refresh { #refresh }

??? question "Подумай: токен на 30 хвилин означає, що Олена входить паролем щопівгодини. А токен на тиждень?"
    Тоді вкрадений токен тиждень працює на зловмисника, і зупинити його нічим (пропуск з печаткою вже на руках). Коротко — незручно, довго — небезпечно. Рішення — два токени з різними ролями.

Короткий **access**-токен (тут 5 хвилин) обмежує шкоду від крадіжки: він «згорає» сам. Але просити пароль кожні 5 хвилин не можна. Тому вхід видає пару: **access** — для кожного запиту, **refresh** — довгий (тут 7 днів), лише для `POST /refresh`, щоб отримати нову пару без пароля.

**Ротація**: кожен refresh використовується один раз і замінюється новим. Якщо той самий refresh приходить удруге — його використали двоє, тобто його вкрали. Невідомо, хто з двох справжній, тому відкликається вся **родина** — усі токени цього входу:

```python title="auth_app.py (фрагмент)"
@app.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshIn) -> TokenPair:
    claims = decode(body.refresh_token, "refresh")
    record = store.refresh.get(claims["jti"])
    if record is None:
        raise unauthorized("невідомий refresh-токен")
    if record["used"]:                                     # украдений і вже використаний кимось іншим
        store.revoked_families.add(record["family"])
        raise unauthorized("повторне використання refresh-токена: усю сесію відкликано")
    record["used"] = True
    return issue(claims["sub"], family=record["family"])
```

```text
--- 3. ротація refresh і повторне використання
   POST /refresh                      → нова пара, refresh змінився: True
   той самий старий refresh ще раз    → 401 {'detail': 'повторне використання refresh-токена: усю сесію відкликано'}
   новий refresh після цього          → 401 {'detail': 'сесію відкликано'}
   новий access після цього           → 401 {'detail': 'сесію відкликано'}
```

Злодій і справжній користувач обидва втратили доступ — користувач увійде паролем знову, а злодій ні. Без ротації вкрадений refresh давав би нові access-токени тиждень.

## Відкликання { #revocation }

JWT «не потребує стану» — доки не треба вийти. Вихід — це сервер, який **пам'ятає**, що певні токени вже не діють:

```text
--- 4. вихід: сервер пам'ятає відкликане
   access після /logout               → 401 {'detail': 'сесію відкликано'}
   refresh після /logout              → 401 {'detail': 'сесію відкликано'}
   другий пристрій                    → 200 {'user': 'olena', 'jti': 'c182c2bb'}
   відкликаних родин на сервері: 2
   другий пристрій після /logout-all  → 401 {'detail': 'токен відкликано (вихід на всіх пристроях)'}
```

??? question "Подумай: чому «відкликаних родин на сервері: 2», хоча `/logout` викликали лише раз?"
    Першу родину відкликала ротація в попередньому розділі (повторне використання refresh). Другу — `/logout`. Кожне відкликання — запис, який сервер мусить тримати, поки не мине `exp` токенів цієї родини.

| Спосіб | Що зберігати | Що відкликає | Ціна |
|---|---|---|---|
| короткий `exp` | нічого | нічого — лише обмежує час | до `exp` токен живий |
| чорний список `jti` / родин | id до їхнього `exp` (Redis з TTL) | один вхід | запит у сховище на кожен запит |
| `token_version` у користувача | одне число | **усі** токени користувача («вийти скрізь», зміна пароля) | читання користувача на кожен запит |
| новий секрет підпису | нічого | **усі** токени **всіх** | усі входять заново |

Запис у чорному списку потрібен лише до `exp` відкликаного токена — далі він і так недійсний. Тому в Redis такі ключі ставлять з TTL, що дорівнює решті строку дії токена.

## Сесія в cookie { #session }

Сесія — протилежний підхід, «номерок у гардеробі»: у cookie лише випадковий рядок, а все інше — на сервері. **Cookie** — невеликий рядок, який сервер просить браузер зберегти (`Set-Cookie`), і браузер сам надсилає його назад з кожним запитом на той самий сайт.

```python title="auth_app.py (фрагмент)"
sid = secrets.token_urlsafe(32)                     # випадковий ідентифікатор, у ньому нічого немає
store.sessions[sid] = form.username
response.set_cookie("sid", sid, httponly=True, secure=True, samesite="lax", max_age=3600)
```

```text
--- 6. сесія в cookie
   Set-Cookie: sid …; HttpOnly; Max-Age=3600; Path=/; SameSite=lax; Secure
   GET /session/me (cookie сам)       → 200 {'user': 'olena'}
   по http: cookie є в клієнті: True | надіслано з запитом → GET /session/me 401
   після DELETE /session              → 401 {'detail': 'немає сесії'}
```

??? question "Подумай: третій рядок — cookie в клієнті **є**, а сервер каже `401`. Чому?"
    Через атрибут `Secure`: такий cookie браузер (і `TestClient`) надсилає лише по HTTPS. Другий клієнт ходив на `http://testserver` — cookie отримав, але назад не надіслав.

| Атрибут | Що робить |
|---|---|
| `HttpOnly` | JavaScript сторінки не прочитає cookie: XSS не вкраде вхід (але може робити запити від імені користувача, поки сторінка відкрита) |
| `Secure` | лише по HTTPS. Клієнт по `http://` cookie має, але **не надсилає** — у прикладі `401` |
| `SameSite=Lax` | cookie не йде з чужих сайтів у `POST`, `fetch`, `<iframe>`; йде лише при переході за посиланням (`GET` верхнього рівня) |
| `SameSite=Strict` | не йде з чужих сайтів узагалі — навіть перехід за посиланням з пошти приходить «без входу» |
| `SameSite=None` | йде завжди; браузери вимагають разом з `Secure` |
| `Max-Age` / `Expires` | без них cookie живе до закриття браузера |

**XSS** (cross-site scripting) — чужий JavaScript, який потрапив на вашу сторінку (наприклад, через неекранований коментар). Він працює з правами вашої сторінки.

Вихід миттєвий: запис видалено — cookie нічого не означає. Ціна — запит у сховище сесій на кожен запит і спільне сховище (Redis, база) для кількох процесів сервера.

## CSRF: cookie надсилає браузер, а не ваш скрипт { #csrf }

**CSRF** (cross-site request forgery, підробка міжсайтового запиту) — коли чужий сайт змушує браузер користувача надіслати запит на ваш сайт.

Cookie браузер додає **сам** — і до запиту, який ініціював чужий сайт. Сторінка `evil.example` з прихованою формою `<form action="https://app.example.com/session/transfer" method="post">` виконає переказ від імені користувача, який увійшов у `app.example.com`. CORS тут не допоможе: він ховає **відповідь**, а запит виконується ([Помилка CORS у FastAPI: що це і як виправити](../06_middleware_cache_jobs/cors.md#demo)).

```python title="auth_app.py (фрагмент)"
@app.post("/session/transfer-safe")
def transfer_safe(user: SessionUser, request: Request) -> dict[str, str]:
    origin = request.headers.get("origin")
    if origin not in ALLOWED_ORIGINS:                    # немає Origin або чужий — відмова
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=f"чуже джерело: {origin}")
    return {"done": f"переказ від {user}"}
```

```text
--- 7. CSRF: дія з cookie і чужий сайт
   transfer, Origin https://evil.example → 200 {'done': 'переказ від olena'}
   transfer-safe, Origin https://evil.example → 403 {'detail': 'чуже джерело: https://evil.example'}
   transfer, Origin https://app.example.com → 200 {'done': 'переказ від olena'}
   transfer-safe, Origin https://app.example.com → 200 {'done': 'переказ від olena'}
   transfer-safe без Origin           → 403 {'detail': 'чуже джерело: None'}
   Bearer-ендпоінт без заголовка      → 401 {'detail': 'Not authenticated'}
```

`TestClient` надсилає cookie з кожним запитом, як браузер. Захист від CSRF для API з cookie — кілька шарів:

1. **`SameSite=Lax` або `Strict`** — браузер не надішле cookie з міжсайтового `POST`. Але «сайт» для `SameSite` — це домен разом з піддоменами: `evil.example.com` і `app.example.com` — один сайт.
2. **Перевірка `Origin`** (або `Sec-Fetch-Site: same-origin`) для кожного методу, що змінює дані. Браузер ставить `Origin` у міжсайтові `POST` сам, і скрипт підробити його не може. Немає `Origin` — відмова (старі клієнти рідкісні, а скрипт без браузера не має cookie користувача).
3. **CSRF-токен** (synchronizer або double-submit) — коли `Origin` недоступний чи потрібен ще один шар. Так робить Django ([Сесії в Django-книзі](https://nikoriak.dev/notes_chat_app/07_auth_and_security/sessions_flow_full/)).

??? question "Подумай: чому останній рядок — Bearer-ендпоінт — не вразливий до тієї самої атаки?"
    Чужа сторінка не знає токена, а браузер сам заголовок `Authorization` не додає. Немає токена — `401`. CSRF — проблема саме того, що браузер надсилає **автоматично**: cookie.

## Де зберігати токен у браузері { #browser-storage }

| Де | XSS (чужий скрипт на сторінці) | CSRF | Після перезавантаження |
|---|---|---|---|
| `localStorage` / `sessionStorage` | **читає токен** і відправляє собі — злодій користується ним з будь-якого місця до `exp` | не стосується | є |
| змінна в пам'яті JS | читає, поки сторінка відкрита | не стосується | треба знову (тихий refresh) |
| cookie `HttpOnly; Secure; SameSite` | не прочитає; може лише робити запити, поки сторінка відкрита | **потрібен захист** (вище) | є |
| BFF: cookie сесії до свого бекенду, токени лише на сервері | не прочитає | захист для cookie | є |

Від XSS не захищає жоден варіант: шкідливий скрипт на сторінці діє від імені користувача. Але з `HttpOnly` він не **винесе** токен назовні, і атака закінчується, щойно користувач закрив вкладку. Тому для браузера: access — у пам'яті, refresh — у cookie `HttpOnly; Secure; SameSite=Strict` з `Path=/refresh`, або весь обмін токенами на сервері (Backend for Frontend). Для мобільного застосунку чи скрипта питання не стоїть: токен — у захищеному сховищі ОС чи змінній середовища, CSRF немає.

## Скидання пароля { #password-reset }

Окремий вхід «без пароля» — тому найчастіше вразливий. Дві вимоги: не розкривати, хто зареєстрований, і зробити посилання одноразовим.

```mermaid
sequenceDiagram
    participant U as Користувач
    participant A as API
    participant M as Пошта

    U->>A: POST /password-reset email
    A->>A: є користувач з таким email?
    A->>M: так — лист з /reset?token=…
    A-->>U: 202 «якщо такий email є, лист надіслано»<br>(однаково, є email чи ні)
    U->>A: POST /password-reset/confirm token + новий пароль
    A->>A: підпис, exp, type = reset,<br>pwd = відбиток поточного хешу?
    A->>A: новий хеш, token_version += 1
    A-->>U: 204
    Note over A: старий хеш змінився — те саме посилання<br>вже не пройде перевірку pwd
```

```text
--- 8. скидання пароля
   POST /password-reset olena@example.com → 202 {'detail': 'якщо такий email є, лист надіслано'}
   POST /password-reset nobody@example.com → 202 {'detail': 'якщо такий email є, лист надіслано'}
   листів: 1 | кому: ['olena@example.com']
   посилання: https://app.example.com/reset?token=… | type: reset
   reset-токен як access              → 401 {'detail': 'потрібен access-токен'}
   confirm                            → 204
   те саме посилання вдруге           → 401 {'detail': 'посилання вже використано'}
   access, виданий до зміни пароля    → 401 {'detail': 'токен відкликано (вихід на всіх пристроях)'}
   вхід зі старим паролем             → 401 {'detail': "неправильне ім'я або пароль"}
   вхід з новим паролем               → 200
```

??? question "Подумай: reset-токен — це JWT без жодного запису на сервері. Як тоді «те саме посилання вдруге» отримало `401`?"
    У токені є `pwd` — відбиток поточного хешу пароля. Після `confirm` хеш змінився, відбиток теж, і старий токен більше не збігається. Сервер нічого не запам'ятовував — «одноразовість» випливає зі зміни самого пароля.

- **Однакова відповідь** для відомого й невідомого email — інакше форма скидання стає способом перевіряти, хто зареєстрований. Час відповіді теж має бути однаковим: лист надсилають у фоні, а не в запиті.
- **Одноразовість без таблиці**: токен містить відбиток поточного хешу пароля (`pwd`). Пароль змінився — відбиток інший. Ту саму ідею використовує Django: токен скидання залежить від хешу пароля й часу останнього входу.
- **Зміна пароля відкликає все** (`token_version += 1`): якщо пароль скидали через крадіжку, злодійський токен перестає діяти.
- **Посилання будують з налаштувань, а не з `Host` запиту** — інакше атакувальник отримає лист зі своїм доменом ([Host-заголовок](secrets_and_headers.md#trusted-host)).

## У News Hub { #news-hub }

News Hub має одного адміністратора і автентифікує лише його. Код і всі перевірки — [Крок 8. Адмін і JWT](../tutorials/08_security/admin_jwt.md); що з цієї сторінки там є, а чого немає:

| Ідея | News Hub |
|---|---|
| схема | `HTTPBearer(auto_error=False)` — свої `401` з причиною й `WWW-Authenticate: Bearer` |
| вхід | `POST /api/admin/token` з JSON (`TokenRequest`), не формою OAuth2; у `/docs` **Authorize** приймає готовий токен (на сервері `/docs` вимкнено: `DOCS_ENABLED=false`) |
| відповідь з токеном | `Cache-Control: no-store` — токен не осідає в кешах проксі й браузера |
| перебір пароля | за IP — 5 спроб за 300 с; за ім'ям — 20 невдалих за 900 с з усіх адрес → `429` з `Retry-After` ([було → стало](secrets_and_headers.md#news-hub-fixes)) |
| хеш пароля | bcrypt напряму, без passlib і pwdlib ([Паролі: News Hub](passwords.md#news-hub)) |
| перевірки `decode` | `algorithms=["HS256"]` з коду, `require: ["exp", "sub", "role"]` |
| строк | 30 хвилин (`JWT_EXPIRE_MINUTES`) |
| refresh, ротація | немає: адмін входить паролем знову |
| відкликання | немає; лише зміна `JWT_SECRET` — відкликає все ([межі рішення](../tutorials/08_security/admin_jwt.md#limits)) |
| `type`, `aud`, `iss` | немає: токен одного типу, один сервіс, `JWT_SECRET` не використовується ні для чого іншого |
| cookie, CSRF | немає cookie — немає CSRF; тому й CORS не потребує `allow_credentials` ([Помилка CORS у FastAPI: що це і як виправити](../06_middleware_cache_jobs/cors.md#news-hub)) |

Бот і webhook автентифікуються інакше: Telegram — секретним заголовком, зовнішній планувальник — підписом HMAC ([Що таке webhook і як перевірити підпис HMAC](webhooks_and_signatures.md)).

## Типові помилки { #mistakes }

| Помилка | Наслідок | Як правильно |
|---|---|---|
| вважати, що `OAuth2PasswordBearer` перевіряє токен | будь-який рядок у `Bearer` проходить | `jwt.decode` у своїй залежності |
| токен = ім'я чи id користувача (крок 3 підручника в продакшні) | будь-хто пише чужий токен сам | підписаний JWT або випадковий id сесії |
| `jwt.decode(token, key)` без `algorithms` | PyJWT ≥ 2 кидає `DecodeError`; старий код міг приймати будь-який алгоритм | `algorithms=["HS256"]` з коду |
| `algorithms` з налаштувань чи з заголовка токена | атакувальник обирає алгоритм | константа в коді |
| токен без `exp` або `exp` на тиждень | украдений токен діє вічно чи тиждень | access — хвилини, refresh — окремо |
| refresh і access без `type` | refresh працює як access | свій claim `type` і перевірка |
| той самий refresh можна вживати багато разів | украдений refresh — тиждень доступу | ротація + відкликання родини при повторі |
| секрет у payload | його прочитає будь-хто | payload — лише id і ролі |
| `localStorage` для токена в SPA | XSS виносить токен | пам'ять + `HttpOnly`-cookie для refresh, або BFF |
| cookie без `Secure` / `HttpOnly` / `SameSite` | перехоплення по HTTP, крадіжка через XSS, CSRF | усі три |
| cookie-автентифікація без перевірки `Origin` / CSRF-токена | дії з чужих сайтів | `SameSite` + `Origin` або CSRF-токен |
| JSON у `POST /token` з `OAuth2PasswordRequestForm` | `422` | форма; або свій ендпоінт з JSON і `HTTPBearer` |
| «немає такого email» у скиданні пароля | перебір зареєстрованих | однакова відповідь і час |
| посилання скидання з `request.url_for` без TrustedHost | лист з доменом атакувальника | адреса з налаштувань |

## Налагодження { #debugging }

- **Що в токені?** `jwt.decode(token, options={"verify_signature": False})` або розібрати base64 вручну, як у [простому Python](#plain-python). Лише для налагодження: такий виклик у коді сервера — дірка.
- **`401 Not authenticated` при правильному токені.** Заголовок має бути рівно `Authorization: Bearer <токен>`; проксі (nginx) інколи не передає `Authorization` далі.
- **`ExpiredSignatureError` одразу після входу.** Годинник сервера, що видає токени, і того, що перевіряє, розійшлися: `date -u` на обох; `leeway` у кілька секунд.
- **Cookie не приходить.** DevTools → Application → Cookies: чи є `Secure` при `http://localhost` (Chrome дозволяє `Secure` на `localhost`, інші клієнти — ні); `SameSite` для запиту з іншого порту чи домену; `Path`.
- **У `/docs` Authorize не працює.** `tokenUrl` — шлях ендпоінта входу відносно кореня; він приймає форму, а не JSON.
- **`UnicodeEncodeError` у клієнті з токеном.** Значення заголовків HTTP — ASCII: `Bearer будь-що` кирилицею клієнт `httpx` навіть не надішле. Справжній JWT складається лише з ASCII-символів base64url.

## Безпека й межі { #security }

- **Будь-який токен і cookie — пред'явницькі.** Лише HTTPS, короткий строк, не в URL (адреси потрапляють у журнали — [журнали без секретів](secrets_and_headers.md#logging)).
- **Секрет підпису — найцінніше.** Хто його знає, той сам випускає «справжні» токени для будь-кого ([слабкий секрет](secrets_and_headers.md#weak-secret)).
- **HS256 — один секрет для підпису й перевірки.** Якщо токени перевіряють кілька сервісів, кожен з них може й випускати токени. Тоді — асиметричні RS256/ES256/EdDSA: підписує лише сервер входу, решта мають тільки публічний ключ.
- **Вхід — найпривабливіша ціль.** Ліміт спроб за IP **і** за ім'ям ([ліміт входу](secrets_and_headers.md#login-rate-limit)), повільний хеш ([Паролі](passwords.md)), однакові відповіді.
- **Свій вхід — не завжди потрібен.** Вхід через OpenID Connect (Google, корпоративний IdP) знімає з вас зберігання паролів, скидання і другий фактор; сервер тоді лише перевіряє токени провайдера.

## Перевір себе { #questions }

1. Що робить `OAuth2PasswordBearer` і чого він не робить?
2. Чому `POST /token` з JSON дає `422`?
3. Що можна прочитати з JWT без ключа? Що без ключа зробити неможливо?
4. Навіщо в токені власний claim `type`?
5. Що означає повторне використання refresh-токена і що робить сервер?
6. Три способи відкликати JWT і що кожен відкликає.
7. Чому cookie-автентифікація потребує захисту від CSRF, а `Authorization: Bearer` — ні?
8. Чим небезпечний `localStorage` для токена і що натомість?
9. Як зробити посилання скидання пароля одноразовим без таблиці токенів?
10. Чому токен «ім'я користувача» з кроку 3 підручника FastAPI не можна залишати в справжньому застосунку?

??? success "Відповіді"

    1. Читає `Authorization: Bearer …` і повертає рядок токена (або `401`, якщо заголовка немає) та описує схему для OpenAPI. Не перевіряє ні підпис, ні строк — це робить ваш код.
    2. `OAuth2PasswordRequestForm` — форма `application/x-www-form-urlencoded`, як вимагає потік «password» OAuth2.
    3. Header і payload — це base64. Змінити їх і отримати правильний підпис без секрету неможливо.
    4. Різні токени (access, refresh, reset) підписано тим самим ключем; без `type` довгий refresh чи reset пройде як access.
    5. Токен використали двоє — його вкрали. Сервер відкликає всю родину токенів цього входу; справжній користувач увійде паролем знову.
    6. Чорний список `jti`/родин до `exp` — один вхід; `token_version` користувача — усі його токени; новий секрет — усі токени всіх.
    7. Cookie браузер додає сам, і до запиту з чужого сайту; заголовок `Authorization` браузер сам не додає, а чужий сайт токена не знає.
    8. Будь-який XSS читає `localStorage` і виносить токен. Натомість: access у пам'яті, refresh у cookie `HttpOnly; Secure; SameSite`, або токени лише на бекенді (BFF).
    9. Покласти в токен відбиток поточного хешу пароля: після зміни пароля відбиток інший, і старе посилання не проходить.
    10. Його не треба красти — досить знати ім'я: `Bearer olena` проходить без входу. Токен має містити підпис, який може поставити лише сервер.

## Що далі { #next }

[Авторизація у FastAPI: ролі, scopes і права на запис](authorization.md) — ми знаємо, хто це; тепер — що йому можна.

**Джерела:** FastAPI — [Security: First Steps](https://fastapi.tiangolo.com/tutorial/security/first-steps/), [Get Current User](https://fastapi.tiangolo.com/tutorial/security/get-current-user/), [Simple OAuth2 with Password and Bearer](https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/), [OAuth2 with Password (and hashing), Bearer with JWT tokens](https://fastapi.tiangolo.com/tutorial/security/oauth2-jwt/); [RFC 7519 — JSON Web Token](https://datatracker.ietf.org/doc/html/rfc7519), [RFC 8725 — JWT Best Current Practices](https://datatracker.ietf.org/doc/html/rfc8725), [RFC 6749 — OAuth 2.0](https://datatracker.ietf.org/doc/html/rfc6749); [PyJWT — Usage](https://pyjwt.readthedocs.io/en/stable/usage.html); [pwdlib](https://frankie567.github.io/pwdlib/); OWASP — [Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [Cross-Site Request Forgery Prevention Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html), [Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html), [JSON Web Token Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/JSON_Web_Token_Cheat_Sheet.html); [MDN — Set-Cookie](https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Set-Cookie); Django-книга — [Автентифікація](https://nikoriak.dev/notes_chat_app/07_auth_and_security/auth_basics_full/), [Сесії](https://nikoriak.dev/notes_chat_app/07_auth_and_security/sessions_flow_full/).
