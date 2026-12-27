---
title: "Тести безпеки API на Python: атаки як тести pytest"
description: "Як перевірити безпеку API тестами: кожна атака окремим випадком pytest, тест на маршрути без захисту, завелике тіло запиту і чого тести не бачать."
---

# Тести безпеки API на Python: атаки як тести pytest

**Коротко.** Кожен спосіб обходу запиши окремим тестом: чужий токен, прострочений підпис, внутрішня адреса. Найкорисніший тест обходить усі маршрути застосунку й порівнює їх зі списком публічних: новий ендпоінт без захисту він знайде сам. Різницю в часі порівняння секретів тести не бачать, це перевіряє людина.

> Крок 8 · розділ 4 з 4. Код: [`tests/unit/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security/tests/unit), [`tests/integration/`](https://github.com/NikoriakViktor/news_hub/tree/main/steps/08_security/tests/integration), [`tests/integration/conftest.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/conftest.py).
> Теорія: [Частина VIII. Безпека API](../../08_security/README.md); шари тестів — [крок 5](../05_api_testing/test_layers.md).

> **Що ти винесеш з цього розділу.** Ти побачиш, як перетворити кожну відому атаку на окремий тест, як одним тестом гарантувати, що новий ендпоінт не залишиться без захисту, і як перевірити самі тести — навмисними поломками коду. А ще — чесний перелік того, що тести **не** бачать.

## Задача { #task }

Тарас питає: «Ти написав захист. А звідки ти знаєш, що він працює — і що працюватиме через місяць, коли хтось додасть новий ендпоінт?» Захист, який не перевірено атакою, — лише надія. Тести кроку мають довести три речі:

1. кожна перевірка (токен, адреса, підпис) відкидає підробку — кожен відомий спосіб обходу як окремий тест;
2. кожен ендпоінт справді викликає перевірку — і **новий** ендпоінт не забуде її;
3. старі тести кроків 2–7 перевіряють те саме, що й раніше, хоча запис тепер закритий.

І чесно визначити, чого тести **не** бачать.

Аналогія — пожежна інспекція. Інспектор не питає «у вас є вогнегасники?», а підпалює урну й дивиться, чи спрацює сигналізація. І ходить по **всіх** кімнатах за планом будівлі, а не лише по тих, що йому показали.

## Файли й кількість тестів { #files }

| Файл | Що перевіряє | Тестів |
|---|---|---:|
| [`tests/unit/test_security.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_security.py) | хеш і сіль, 72 байти, вхід (4 випадки), строк дії, допуск на годинники (`leeway`); 7 підроблених токенів (інший секрет, `alg: none`, HS512 тим самим секретом, змінений payload, без `role`, без `exp`, не JWT); налаштування з середовища; `LoginGuard` — лічильник на ім'я, регістр, скидання після успіху | 18 |
| [`tests/unit/test_safe_fetch.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_safe_fetch.py) | 16 адрес `is_public_ip`; 14 заборонених URL; 3 дозволені; явна політика; IPv4 всередині IPv6 | 35 |
| [`tests/unit/test_webhooks.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/unit/test_webhooks.py) | підпис повертає id доставки; 11 способів підробити (змінене тіло, інший порядок байтів, чужий секрет, старий і майбутній час, змінений час, змінений id, немає id, id з `../`, немає заголовків, час не число); id займається один раз; повтор з новим часом — той самий id; секрет Telegram | 15 |
| [`tests/integration/test_admin_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_admin_api.py) | `PUBLIC` = усі незахищені маршрути; кожен закритий без токена → 401 (14 випадків); вхід, 4 погані входи, brute-force → 429, прострочений, `alg: none`, роль → 403, не налаштовано → 503, Swagger; токен — `no-store`; 20 невдач на одне ім'я → 429; заголовки безпеки; `DOCS_ENABLED` (7 значень) | 36 |
| [`tests/integration/test_sources_ssrf.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_sources_ssrf.py) | справжній aiohttp проти двох локальних серверів: стрічка через перенаправлення; перенаправлення на внутрішній сервіс, метадані, `file://` → 400 (внутрішній сервер — 0 запитів); HTML, ~2,6 МБ без `Content-Length`, петля → 502; `localhost` за DNS → 400; 5 небезпечних джерел не зберігаються; CRUD джерел | 14 |
| [`tests/integration/test_webhooks_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_webhooks_api.py) | 202 без JWT; 4 × 401; точний повтор → 200 і те саме завдання; повтор з новим підписом не збирає вдруге; непідписане сміття — 401, а не 422; без секрету — 503 | 9 |
| [`tests/integration/test_api.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_api.py) (новий тест) | завелике тіло → 413 і від адміна, і від аноніма; тіло шматками без `Content-Length` → 413; нічого не збережено | 1 |
| [`tests/integration/test_redis.py`](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/tests/integration/test_redis.py) (новий тест) | Redis недоступний — вхід адміна `503` з `Retry-After: 60`, а не вхід без ліміту ([fail-closed](admin_jwt.md#login-redis-down)) | 1 |
| **разом** | 68 unit + 61 integration | **129** |

Разом з тестами кроків 2–7 (193) — 322: `pytest -q` → `322 passed, 2 deselected`, `pytest -q -m unit` → `192 passed, 132 deselected`.

Ні мережі, ні справжнього DNS-сервера: SSRF-тести працюють проти локальних aiohttp-серверів, а `localhost` резолвиться без мережі.

## Фікстури: `client` — адмін, `anon` — будь-хто { #fixtures }

??? question "Подумай: після кроку 8 запис закрито. Що станеться з сотнею старих тестів, які роблять `client.post("/api/news", ...)` без токена?"
    Вони всі отримали б `401` і впали. Переписувати кожен — довго й ризиковано. Простіше змінити **фікстуру**: `client` тепер надсилає токен адміна, і старі тести перевіряють те саме, що й раніше. А для перевірок безпеки з'являється друга фікстура — `anon`, клієнт без токена, як будь-хто з інтернету.

Секрети для тестів — явні тестові значення в `conftest.py`, задані **до** імпорту застосунку, а не з `.env`:

```python title="tests/integration/conftest.py (фрагмент)"
ADMIN_PASSWORD = "test-admin-password"
os.environ.update({
    "JWT_SECRET": "test-jwt-secret-" + "x" * 32,
    "ADMIN_USERNAME": "admin",
    "ADMIN_PASSWORD_HASH": hash_password(ADMIN_PASSWORD, rounds=4),    # 4 раунди — швидко; у проді 12
    "WEBHOOK_SECRET": "test-webhook-secret-" + "y" * 32,
})


@pytest.fixture
def anon() -> Iterator[TestClient]:
    """Крок 8: клієнт без токена — як будь-хто в інтернеті."""
    ...


@pytest.fixture
def client(anon: TestClient) -> TestClient:
    """Синхронний клієнт адміна: застосунок крутиться у своєму потоці й циклі подій (portal)."""
    anon.headers.update(admin_headers())
    return anon
```

Змінились лише два старі тести: `test_openapi_lists_endpoints` — нові шляхи в переліку; `test_failed_commit_is_500_not_200` — його власний `TestClient` тепер з токеном (`headers=client.headers`).

## Тест «нічого не забули» { #public }

Небезпека `dependencies=[AdminDep]` — **забути** його на новому ендпоінті.

??? question "Подумай: як написати тест, який впаде, коли хтось через рік додасть ендпоінт без `AdminDep` — хоча про цей ендпоінт тест нічого не знає?"
    Тест має брати перелік ендпоінтів **із самого застосунку**, а не зі свого списку. FastAPI знає всі маршрути (`app.routes`) і дерево залежностей кожного (`route.dependant`). Тест обходить усі маршрути, шукає `require_admin` у залежностях і порівнює множину незахищених з явним списком `PUBLIC`. Новий ендпоінт без захисту з'явиться в різниці множин — і тест упаде, назвавши його.

```python title="tests/integration/test_admin_api.py"
# Єдині ендпоінти без токена адміна. Новий ендпоінт сюди не потрапить сам: або AdminDep, або рішення тут.
PUBLIC = {
    ("GET", "/health"), ("GET", "/api/news"), ("GET", "/api/news/search"), ("GET", "/api/news/count"),
    ("GET", "/api/news/stats"), ("GET", "/api/news/{news_id}"),
    ("POST", "/api/admin/token"),                   # вхід — пароль
    ("POST", "/api/webhooks/scrape"),               # свій захист — підпис HMAC (test_webhooks_api.py)
}


def admin_protected(route: APIRoute) -> bool:
    stack = list(route.dependant.dependencies)
    while stack:
        dependency = stack.pop()
        if dependency.call is require_admin:
            return True
        stack.extend(dependency.dependencies)
    return False


def test_every_other_endpoint_requires_admin() -> None:
    unprotected = {(method, path) for method, path, route in endpoints() if not admin_protected(route)}
    assert unprotected == PUBLIC


@pytest.mark.parametrize(("method", "path"), sorted({(m, p) for m, p, _ in endpoints()} - PUBLIC))
def test_anonymous_gets_401(anon: TestClient, method: str, path: str) -> None:
    url = path.replace("{news_id}", "1").replace("{job_id}", "abc").replace("{source_id}", "1")
    response = anon.request(method, url, json={})
    assert response.status_code == 401, response.text
    assert response.headers["WWW-Authenticate"] == "Bearer"
```

Перший тест перевіряє **структуру** (залежність є), другий — **поведінку** (без токена справді `401`). Параметри другого будуються з маршрутів застосунку, тож новий закритий ендпоінт сам отримує свій випадок.

Перевіримо, що тест ловить забутий захист: у копії кроку прибираємо `dependencies=[AdminDep]` з `DELETE /api/news` і запускаємо файл:

```text
FAILED tests/integration/test_admin_api.py::test_every_other_endpoint_requires_admin
FAILED tests/integration/test_admin_api.py::test_anonymous_gets_401[DELETE-/api/news]
FAILED tests/integration/test_admin_api.py::test_anonymous_cannot_wipe_the_database
FAILED tests/integration/test_admin_api.py::test_expired_token_is_401 - KeyEr...
FAILED tests/integration/test_admin_api.py::test_unsigned_token_is_401 - KeyE...
FAILED tests/integration/test_admin_api.py::test_valid_token_without_admin_role_is_403
FAILED tests/integration/test_admin_api.py::test_not_configured_is_503 - Asse...
FAILED tests/integration/test_admin_api.py::test_swagger_has_authorize_button
8 failed, 28 passed in 0.86s
```

У повідомленні першого тесту видно, який саме маршрут лишився відкритим:

```text
E         Extra items in the left set:
E         ('DELETE', '/api/news')
```

Якщо маршрут **має** бути публічним, його додають у `PUBLIC` — це рішення видно в рецензії коду, а не відкритий ендпоінт, про який ніхто не знає.

## Атаки як тести { #attacks }

Кожен відомий спосіб обійти перевірку — окремий випадок `parametrize`. Підроблені токени:

```python title="tests/unit/test_security.py (фрагмент)"
def forged_tokens() -> dict[str, str]:
    exp = int((datetime.now(timezone.utc) + timedelta(minutes=5)).timestamp())
    claims = {"sub": "admin", "role": "admin", "exp": exp}
    good = create_access_token(SETTINGS, "admin")
    header, _, signature = good.split(".")
    return {
        "інший секрет": jwt.encode(claims, "x" * 64, algorithm="HS256"),
        "alg none": f"{_b64({'alg': 'none', 'typ': 'JWT'})}.{_b64(claims)}.",
        "HS512 тим самим секретом": jwt.encode(claims, SECRET, algorithm="HS512"),
        "змінений payload": f"{header}.{_b64({**claims, 'sub': 'hacker'})}.{signature}",
        "без role": jwt.encode({"sub": "admin", "exp": exp}, SECRET, algorithm="HS256"),
        "без exp": jwt.encode({"sub": "admin", "role": "admin"}, SECRET, algorithm="HS256"),
        "не JWT": "abc.def",
    }


@pytest.mark.parametrize("case", list(forged_tokens()))
def test_forged_tokens_are_rejected(case: str) -> None:
    with pytest.raises(jwt.InvalidTokenError):
        decode_token(SETTINGS, forged_tokens()[case])
```

«HS512 тим самим секретом» — підпис справжній, але алгоритм інший. Він не пройде, бо `algorithms=[JWT_ALGORITHM]`: сервер не дає токену самому обирати, як його перевіряти.

??? question "Подумай: тест SSRF отримав `400 заборонена адреса`. Чи доводить це, що сервер не звертався до внутрішнього сервісу?"
    Ні. Код відповіді каже, що **відповів** ендпоінт, а не що **робив** сервер до того. Можна уявити поломку, коли сервер спершу сходив за адресою, а вже потім вирішив «не можна» і відповів `400`. Тому «внутрішній» сервер у тестах рахує запити до себе, і головна перевірка — `assert internal.app[HITS] == []`. Порожній лічильник доводить, що запит не пішов.

```python title="tests/integration/test_sources_ssrf.py (фрагмент)"
@pytest.mark.asyncio
@pytest.mark.parametrize(("path", "reason"), [
    ("/to-internal", "порт"),                 # дозволений сайт перенаправляє на внутрішній сервіс
    ("/to-metadata", "169.254.169.254"),
    ("/to-file", "схема file"),
])
async def test_redirect_is_checked_again(aclient: httpx.AsyncClient, feed: TestServer, internal: TestServer,
                                         local_policy: FetchPolicy, path: str, reason: str) -> None:
    response = await add_and_fetch(aclient, str(feed.make_url(path)))
    assert response.status_code == 400 and reason in response.json()["detail"], response.text
    assert internal.app[HITS] == []
```

Для webhook — випадки підробки й повтору, і окремий тест порядку перевірок: непідписане сміття — `401`, а підписане — `422`. Повтор перевіряють двома тестами API: точна копія запиту і та сама доставка, підписана заново з новим часом. Другий — саме той випадок, який пропускала перша версія кроку:

```python title="tests/integration/test_webhooks_api.py (фрагмент)"
def test_resent_delivery_with_new_signature_does_not_scrape_twice(anon: TestClient) -> None:
    """Раніше ключем повтору був підпис: повтор з новим часом мав новий підпис і запускав збір удруге."""
    delivery = uuid.uuid4().hex
    first = anon.post("/api/webhooks/scrape", content=BODY,
                      headers=signed(delivery=delivery, timestamp=int(time.time()) - 30))
    again = anon.post("/api/webhooks/scrape", content=BODY, headers=signed(delivery=delivery))
    assert (first.status_code, again.status_code) == (202, 200)
    assert again.json()["job_id"] == first.json()["job_id"]
    other = anon.post("/api/webhooks/scrape", content=BODY, headers=signed())       # нова доставка — нове завдання
    assert other.status_code == 202 and other.json()["job_id"] != first.json()["job_id"]
```

Для входу — `test_login_lockout_counts_failures_per_name_from_any_address`. «Тисячу адрес» тест імітує, знявши ліміт на адресу: `monkeypatch.setitem(LIMITS, "login", (1000, 300))` — для цього `LIMITS` і винесено на рівень модуля.

## Завелике тіло запиту: `max_body_size` { #body-limit }

**Задача.** `POST /api/news` приймає JSON з двома короткими рядками. `max_length` у `NewsCreate` обмежує поля, але перевірка йде **після** того, як тіло прочитане й розібране: запит на 500 МБ сервер спершу прочитає в пам'ять, потім розбере JSON і лише тоді відповість `422`. Кожен такий запит займає пам'ять і процесор, а відправити його може будь-хто: тіло читається раніше, ніж перевіряють токен.

??? question "Подумай: хіба `require_admin` не зупинить аноніма з тілом на 500 МБ ще до читання тіла?"
    Ні. FastAPI розв'язує **всі** параметри ендпоінта — і тіло, і залежності — перш ніж викликати функцію, і тіло для моделі читається повністю. Тож ліміт розміру має стояти раніше за всі перевірки: він не залежить від того, хто надіслав запит, і нічого не коштує. Вивід нижче це підтверджує: великий запит без токена отримує `413`, а не `503`.

nginx з `client_max_body_size 1m` ([крок 11](../11_compose_deploy/nginx_real_ip.md)) таке зупиняє, але лише коли запит іде через nginx. У тестах, при запуску `fastapi dev` чи `uvicorn` напряму чи за іншим проксі ліміту немає.

**Зміна.** З FastAPI 0.164 ліміт тіла задається параметром `max_body_size` (у байтах) на застосунку, `APIRouter`, `include_router()` або окремому ендпоінті ([FastAPI: Request Body Limits](https://fastapi.tiangolo.com/advanced/request-body-limits/)). News Hub приймає лише JSON, тож вистачає одного ліміту на весь застосунок:

```python title="news_hub/api.py (фрагмент)"
# Тіло запиту — не більше 1 МіБ: API приймає JSON, а не файли. FastAPI (з 0.164) рахує прочитані байти,
# навіть без Content-Length, і відповідає 413 ще до розбору JSON і до перевірки входу адміна.
# nginx (крок 11) має такий самий ліміт; цей працює й без проксі — у тестах і при запуску uvicorn напряму.
MAX_BODY_SIZE = 1024 * 1024

app = FastAPI(
    ...
    lifespan=lifespan,
    max_body_size=MAX_BODY_SIZE,
)
```

Як це працює, за документацією FastAPI:

- **Рахується все тіло**, а не окреме поле: JSON цілком, а для форми — і файли, і поля, і байти кодування `multipart`. URL і заголовки — поза тілом.
- **Рахуються прочитані байти**, а не заголовок `Content-Length`. Клієнт, що шле тіло шматками (`Transfer-Encoding: chunked`) без `Content-Length`, теж зупиниться, щойно прочитане перевищить ліміт.
- **Відповідь — `413 Content Too Large`**, якщо відповідь ще не почалась. Обробник ендпоінта не викликається, Pydantic тіла не бачить.
- **Ліміти успадковуються:** `None` (за замовчуванням) на роутері чи ендпоінті — «як у того, хто містить»; ендпоінт може задати свій, більший або менший. Ніде не задано — тіло не обмежене. `0` — дозволене лише порожнє тіло.
- **Middleware, що читає тіло** (`await request.body()`), читає його ще до вибору маршруту — для нього діє ліміт застосунку, а не ендпоінта.

**Тест.** Атака — тим самим способом, що й справжня: велике тіло від адміна й від аноніма і тіло шматками без `Content-Length`:

```python title="tests/integration/test_api.py (фрагмент)"
def test_body_over_limit_is_413(client: TestClient, anon: TestClient) -> None:
    """Крок 8: max_body_size — завелике тіло відхиляється до JSON, Pydantic і перевірки JWT."""
    big = {"title": "Гривня " + "x" * MAX_BODY_SIZE, "url": "https://www.rbc.ua/ukr/news/hryvnia-1.html"}
    for c in (client, anon):                      # і адмін, і анонім: тіло читається раніше, ніж перевіряють вхід
        response = c.post("/api/news", json=big)
        assert (response.status_code, response.text) == (413, "Content Too Large")

    def chunks() -> Iterator[bytes]:              # без Content-Length: ліміт рахує прочитані байти
        yield b'{"title": "'
        yield b"y" * (MAX_BODY_SIZE + 1)
        yield b'", "url": "https://www.rbc.ua/ukr/news/hryvnia-2.html"}'

    assert client.post("/api/news", content=chunks(), headers={"Content-Type": "application/json"}).status_code == 413
    assert client.get("/api/news/count").json() == {"count": 0}
```

**Результат.** Без налаштованого входу адміна (`JWT_SECRET` не задано) малий запит доходить до `require_admin` і отримує `503`, а великий зупиняється раніше ([`admin_demo.py`](https://github.com/NikoriakViktor/news_hub/blob/main/examples/security_step/admin_demo.py)):

```text
POST /api/news, тіло > 1 МіБ, без токена -> 413 'Content Too Large'
POST /api/news, мале тіло, без токена    -> 503 {'detail': 'адмін-доступ не налаштовано: задай JWT_SECRET і ADMIN_PASSWORD_HASH'}
```

`max_body_size` — з FastAPI 0.164, тому в `requirements.txt` межа `fastapi[standard]>=0.166` (з 0.166 — ще й [lifespan-залежності](../../03_fastapi_core/dependencies_lifecycle.md#lifespan-deps)).

## Що ловлять тести, а що — ні { #mutations }

Тест, який ніколи не падав, міг бути й порожнім. Перевіримо самі тести: навмисно ламаємо захист у **копії** кроку (код самого кроку не змінюється) і дивимося, чи стане хоч щось червоним. Це називають мутаційним тестуванням.

??? question "Подумай: заміни в `verify_signature` `hmac.compare_digest(...)` на `!=`. Скільки тестів упаде?"
    Жоден:

    ```text
    == compare_digest -> !=
    322 passed, 2 deselected in 9.17s
    ```

    `!=` і `compare_digest` дають **той самий результат** — `True` чи `False`. Різниця лише в **часі**: `!=` зупиняється на першій різниці. Функціональний тест перевіряє результат, тож різниці не бачить. Таку поломку ловить лише рецензія коду.

Усі поломки, кожна запущена на повному `pytest` (крім позначених файлів):

| Поломка | Результат `pytest` |
|---|---|
| прибрати `dependencies=[AdminDep]` з `DELETE /api/news` | `8 failed, 28 passed` у `test_admin_api.py` |
| прибрати `nx=True` у `claim_delivery` | `3 failed, 319 passed`: `test_same_delivery_is_claimed_once` (unit), `test_exact_replay_returns_same_job` і `test_resent_delivery_with_new_signature_does_not_scrape_twice` (API) |
| прибрати `await guard.failed(...)` в `admin_token` | `1 failed, 321 passed`: `test_login_lockout_counts_failures_per_name_from_any_address` |
| прибрати `app.add_middleware(SecurityHeadersMiddleware)` | `1 failed, 321 passed`: `test_security_headers_on_every_answer` |
| прибрати `Cache-Control: no-store` з відповіді входу | `1 failed, 321 passed`: `test_login_and_use_token` (`KeyError`) |
| `max_redirects=0` у фікстурі `local_policy` | `1 failed, 13 passed` у `test_sources_ssrf.py` — розбір у [контрольній точці](checkpoint.md#modify) |
| `hmac.compare_digest(...)` → `signature != sign(...)` | **`322 passed`** — жоден тест не впав |
| `await run_in_threadpool(authenticate, ...)` → `authenticate(...)` | **`322 passed`** — жоден тест не впав |

Дві останні поломки не видні тестам: код дає **той самий результат**, різниця лише в **часі**. Для `compare_digest` — у часі порівняння. Для `run_in_threadpool` — у тому, чи чекають інші запити, поки bcrypt рахує 0,2 с ([вимір](admin_jwt.md#threadpool)): тест робить один запит за раз і цього не бачить. Тому обидва правила записано в `CLAUDE.md` кроку для AI-асистента — «Секрети порівнюються `hmac.compare_digest`, не `==`» і «bcrypt в `async def` — лише через `run_in_threadpool`» — і це пункти рецензії коду.

## Запуск { #run }

```text
$ pytest -q
322 passed, 2 deselected in 8.76s
$ pytest -q -m unit
192 passed, 132 deselected in 4.29s
$ mypy --strict news_hub
Success: no issues found in 18 source files
```

`2 deselected` — справжні виклики LLM з кроку 7 (`pytest -m llm`). Ті самі тести на PostgreSQL і справжньому Redis: `TEST_DATABASE_URL=… TEST_REDIS_URL=… pytest` (команда — у [README кроку](https://github.com/NikoriakViktor/news_hub/blob/main/steps/08_security/README.md)).

Нові залежності мають мінімальні версії з причиною:

```text title="requirements.txt (нове)"
PyJWT>=2.6             # крок 8: JWT адміна (2.4 — виправлено підміну алгоритму, CVE-2022-29217; 2.6 — відхиляє токен «з майбутнього»)
bcrypt>=4.0            # крок 8: хеш пароля адміна — напряму, без passlib (passlib 1.7.4 не працює з bcrypt 5)
```

## Правило { #rule }

!!! tip "Правило"
    Кожен спосіб обходу — окремий випадок тесту; для SSRF перевіряй, що запит **не дійшов**, а не лише код відповіді. Список публічних маршрутів — явний, а тест порівнює його з усіма маршрутами застосунку. Перевіряй і самі тести навмисними поломками. Те, що впливає лише на час (порівняння секретів, bcrypt у циклі подій), тести не бачать — це правило проєкту й пункт рецензії.

**Далі:** [Контрольна точка](checkpoint.md).
